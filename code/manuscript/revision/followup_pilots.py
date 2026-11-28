"""Chronological RENEW sensitivity tests on the two locally decoded captures."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import reviewer_hardware as original

OUT = Path(__file__).resolve().parents[1] / 'supplementary' / 'data'
WINDOW = 256
LAGS = (0, 1, 2, 6, 7)


def fixed_rate(channel, action, noise_scale):
    pairs, power, filters = action
    total = 0.
    for direction in (0, 1):
        user, partner = pairs[:, direction], pairs[:, 1-direction]
        w = filters[:, direction]
        tones = np.arange(len(pairs))
        signal = abs((w.conj()*channel[user, :, tones]).sum(1))**2
        cross = abs((w.conj()*channel[partner, :, tones]).sum(1))**2
        noise = noise_scale*(abs(w)**2).sum(1)
        total += np.log2(1+(power[user]/original.PT)*signal/(noise+(power[partner]/original.PT)*cross)).sum()
    return float(total/len(pairs))


def interval(channel, action, full, projected):
    record, _, _ = original.solver.solve(channel, 'subgrad', eps=full, proj=projected, action=action)
    norm = 3*np.log(2)
    return sum(record['LP_pair'])/original.Q/norm, int(record['U'])/int(record['den'])/norm


def run(mode):
    data = pd.read_csv(Path(__file__).parent/'round2_data'/f'hardware_phase_{mode}.csv')
    with np.load(original.PRIVATE/(mode+'.npz')) as saved:
        frames, early, late = (saved[k] for k in ('frames', 'early', 'later'))
    assert np.array_equal(frames, data.frame) and np.all(np.diff(frames)>0)
    assert set(data.split[:WINDOW]) == {'calibration'} and set(data.split[WINDOW:]) == {'test'}
    meta = json.loads((original.ROOT/f'Gate_2/results/rice_meta_distributed_{mode}_LoS_A.json').read_text())['attrs']
    slots = meta['BS_FRAME_LEN'][0]
    assert slots == len(meta['BS_FRAME_SCHED'][0]) == 59
    period_ms = 1000*slots*meta['SLOT_SAMP_LEN'][0]/meta['RATE'][0]
    assert np.isclose(period_ms,13.216)
    by_frame = {frame: i for i, frame in enumerate(frames)}
    scores = data[['F_score','P_score']].to_numpy()
    scales = data[['qF','qP']].iloc[0].to_numpy()
    assert np.allclose(scales, np.sort(scores[:WINDOW],axis=0)[250])
    joint = (scores/scales).max(axis=1)
    pairs = np.triu_indices(6,1)
    # Exact units of 1/2000 for alpha=.05 and gamma=.01 avoid rank-boundary roundoff.
    level = 100
    adaptive, noise_rows, age_rows = [], [], []
    for i in range(WINDOW,len(frames)):
        frame, h, later, old = int(frames[i]), early[i], late[i], data.iloc[i]
        assert original.solver.digest(h)==old.early_input_sha256 and original.solver.digest(later)==old.later_input_sha256
        act = original.solver.make_action(h,*pairs,'subgrad')
        observed = fixed_rate(later,act,1)
        assert abs(observed-old.later_rate)<1e-9
        rolling = np.nextafter(np.sort(scores[i-WINDOW:i],axis=0)[250],np.inf)
        lp, upper = interval(h,act,*rolling)
        rank = -(-((WINDOW+1)*(2000-level))//2000)
        threshold = np.inf if rank>WINDOW else (-np.inf if rank<=0 else np.partition(joint[i-WINDOW:i],rank-1)[rank-1])
        hit = int(joint[i] <= threshold)
        finite = bool(np.isfinite(threshold))
        lower_a, upper_a = interval(h,act,*np.nextafter(scales*threshold,np.inf)) if finite else (np.nan,np.nan)
        if finite and hit:
            assert lower_a-1e-8 <= observed <= upper_a+1e-8
        roll_hit = int(np.all(scores[i]<=rolling))
        if roll_hit:
            assert lp-1e-8 <= observed <= upper+1e-8
        adaptive.append(dict(mode=mode,frame=frame,joint_score=joint[i],alpha_before=level/2000,rank=rank,
                             threshold=threshold,hit=hit,finite=int(finite),finite_floor=lower_a,finite_ceiling=upper_a,
                             rolling_hit=roll_hit,rolling_floor=lp,rolling_ceiling=upper,observed_rate=observed))
        level += 1-20*(1-hit)
        assert -19<=level<=2001
        for multiplier in (1,2,4):
            # Dividing both powers by the same dyadic factor is exact at the integer tick scale.
            floor = original.solver.lower(h,act[1]/multiplier,act[0],act[2],np.full((3,2,2),scales[1]),original.T).sum()/original.Q/(3*np.log(2))
            rate = fixed_rate(later,act,multiplier)
            if multiplier==1:
                assert abs(floor-old.LP)<1e-9
            if bool(old.hitP):
                assert rate>=floor-1e-9
            noise_rows.append(dict(mode=mode,frame=frame,noise_multiplier=multiplier,rate=rate,floor=floor))
        if all(frame+j in by_frame for j in LAGS):
            for j in LAGS:
                later_index=by_frame[frame+j]
                assert frames[later_index]==frame+j
                rate=fixed_rate(late[later_index],act,1)
                age_rows.append(dict(mode=mode,frame=frame,lag_frames=j,nominal_ms=.016+period_ms*j,
                                     rate=rate,paired_difference=rate-observed,old_floor=old.LP,
                                     above_old_floor=int(rate>=old.LP-1e-9)))
    path=pd.DataFrame(adaptive)
    assert len(path)=={'HUB':1614,'LO':1513}[mode] and (path.rolling_hit.sum()=={'HUB':1565,'LO':1448}[mode])
    assert math.isclose((1-path.hit).mean()-.05,(.05-level/2000)/(.01*len(path)),abs_tol=1e-12)
    noise=pd.DataFrame(noise_rows)
    for field in ('floor','rate'):
        assert (np.diff(noise.pivot(index='frame',columns='noise_multiplier',values=field),axis=1)<=1e-9).all()
    age=pd.DataFrame(age_rows)
    assert age.groupby('lag_frames').size().nunique()==1 and (age.query('lag_frames==0').paired_difference==0).all()
    for name,table in [('feedback',path),('covariance',noise),('aging',age)]:
        table.to_csv(OUT/f'followup_{name}_{mode}.csv',index=False)
    print(mode,'hits',path.hit.sum(),'finite',path.finite.sum(),'full',(path['rank']>WINDOW).sum(),'empty',(path['rank']<=0).sum(),
          'alpha_end',level/2000,'finite hit count',path.query('finite==1').hit.sum(),flush=True)
    print('interval medians rolling, finite adaptive:',(path.rolling_ceiling-path.rolling_floor).median(),
          (path.finite_ceiling-path.finite_floor).median(),flush=True)
    print(noise.groupby('noise_multiplier')[['floor','rate']].median(),flush=True)
    print(age.groupby('lag_frames').agg(n=('rate','size'),rate=('rate','median'),delta=('paired_difference','median'),
                                        above=('above_old_floor','sum')),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['HUB','LO'])
    with threadpool_limits(1):
        run(parser.parse_args().mode)
