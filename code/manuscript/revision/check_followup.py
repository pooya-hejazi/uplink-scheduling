"""Check published follow-up scalars without channel files or scientific libraries."""
import csv
import math
from pathlib import Path
from statistics import median


def joint_window_hits(rows, mode):
    window = 256
    rank = math.ceil(0.975 * (window + 1))
    frames = [int(row['frame']) for row in rows]
    assert frames == sorted(set(frames))
    assert [row['split'] for row in rows] == ['calibration'] * window + ['test'] * (len(rows) - window)
    scores = [(float(row['F_score']), float(row['P_score'])) for row in rows]
    fixed_radii = float(rows[0]['qF']), float(rows[0]['qP'])
    fixed_hits = sum(f <= fixed_radii[0] and p <= fixed_radii[1] for f, p in scores[window:])
    moving_hits = 0
    for i in range(window, len(scores)):
        history = zip(*scores[i - window:i])
        vector, projected = (math.nextafter(sorted(axis)[rank - 1], math.inf) for axis in history)
        if i == window:
            assert math.isclose(vector, fixed_radii[0]) and math.isclose(projected, fixed_radii[1])
        f, p = scores[i]
        moving_hits += f <= vector and p <= projected
    assert (fixed_hits, moving_hits) == {'HUB': (1583, 1565), 'LO': (1146, 1448)}[mode]
    return {'fixed_joint_hits': fixed_hits, 'moving_joint_hits': moving_hits, 'window': window, 'rank': rank}


def check(folder):
    def read(name):
        with (folder/(name+'.csv')).open(encoding='utf-8-sig',newline='') as stream:
            return list(csv.DictReader(stream))

    out={}
    for mode,n,hits,starts in [('HUB',1614,1535,1603),('LO',1513,1441,1335)]:
        original=read('round2_hardware_phase_'+mode)
        sequence=read('followup_feedback_'+mode)
        ages=read('followup_aging_'+mode)
        noise=read('followup_covariance_'+mode)
        assert len(sequence)==n and len(ages)==5*starts and len(noise)==3*n
        scores=[max(float(r['F_score'])/float(r['qF']),float(r['P_score'])/float(r['qP'])) for r in original]
        base={int(r['frame']):r for r in original[256:]}
        a=100
        for i,r in enumerate(sequence,256):
            assert r['frame']==original[i]['frame'] and math.isclose(float(r['alpha_before']),a/2000)
            k=math.ceil(257*(2000-a)/2000)
            assert int(r['rank'])==k and 1<=k<=256 and int(r['finite'])==1
            cut=sorted(scores[i-256:i])[k-1]
            assert math.isclose(float(r['threshold']),cut,abs_tol=1e-12)
            hit=int(r['hit'])
            assert hit==int(scores[i]<=cut)
            a+=1 if hit else -19
        assert sum(int(r['hit']) for r in sequence)==hits
        assert math.isclose((n-hits)/n-.05,(.05-a/2000)/(.01*n),abs_tol=1e-12)
        cohort={f for f in base if all(f+j in base for j in (1,2,6,7))}
        assert len(cohort)==starts
        delta={}
        for j in (0,1,2,6,7):
            group=[r for r in ages if int(r['lag_frames'])==j]
            assert len(group)==len(cohort) and {int(r['frame']) for r in group}==cohort
            for r in group:
                initial=base[int(r['frame'])]
                change=float(r['rate'])-float(initial['later_rate'])
                assert math.isclose(change,float(r['paired_difference']),abs_tol=1e-9)
                assert math.isclose(float(r['nominal_ms']),.016+j*13.216)
                assert int(r['above_old_floor'])==int(float(r['rate'])>=float(initial['LP'])-1e-9)
            delta[j]=median(float(r['paired_difference']) for r in group)
        by_nu={q:{int(r['frame']):r for r in noise if int(r['noise_multiplier'])==q} for q in (1,2,4)}
        assert all(set(cell)==set(base) for cell in by_nu.values())
        for f,r in base.items():
            for field,anchor in [('rate','later_rate'),('floor','LP')]:
                u,v,w=(float(by_nu[q][f][field]) for q in (1,2,4))
                assert math.isclose(u,float(r[anchor]),abs_tol=1e-9) and w<=v+1e-9 and v<=u+1e-9
        out[mode]=dict(test=n,feedback_hits=hits,finite=n,last_error_level=a/2000,
                       common_aging_cohort=starts,paired_change_at_six=delta[6],
                       window_calibration=joint_window_hits(original,mode))
    table=read('followup_o1')
    policies={p:{int(r['block']):r for r in table if r['policy']==p} for p in ('static','adaptive')}
    assert len(table)==128 and all(set(cell)==set(range(64)) for cell in policies.values())
    differences=[]
    for b in range(64):
        s,t=[policies[p][b] for p in ('static','adaptive')]
        assert s['input_sha256']==t['input_sha256'] and s['baseline_gap']==t['baseline_gap']
        for r in (s,t):
            ids=list(map(int,r['selected_entries'].split()))
            assert len(ids)==len(set(ids))==int(r['entries'])==64 and max(ids)<7936 and min(ids)>=0
            assert int(r['children_per_entry'])==256 and float(r['gap'])<=float(r['baseline_gap'])
        differences.append(float(s['gap'])-float(t['gap']))
    signs=[sum(x>0 for x in differences),differences.count(0),sum(x<0 for x in differences)]
    assert signs==[56,7,1]
    out['O1']=dict(tiles=64,boxes_per_tile_per_policy=16384,adaptive_better_equal_worse=signs,
                   median_paired_gain=median(differences))
    return out


if __name__=='__main__':
    print(check(Path(__file__).resolve().parents[1]/'supplementary/data'))
