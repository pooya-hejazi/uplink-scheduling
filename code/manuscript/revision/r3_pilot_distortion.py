"""Held-out decomposition, frame-matched six-user outcomes and coherent gain sensitivity."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from numba import njit
from threadpoolctl import threadpool_limits

import reviewer_hardware as original
from enclosures import dn, up, dotbox, logi, PT, Q

OUT=Path(__file__).resolve().parents[1]/'supplementary/data'
LEVELS=(0,5,10,20)


@njit(cache=True,fastmath=False)
def floors(h,p,pairs,filters,r,T):
    totals=np.zeros(4,dtype=np.int64)
    for s in range(len(pairs)):
        pair_logs=np.zeros(4)
        for t in range(2):
            i,j=pairs[s,t],pairs[s,1-t]
            w=filters[s,t]
            norm2=0.
            for a in w:
                norm2=up(norm2+up(up(a.real*a.real)+up(a.imag*a.imag)))
            pad=up(up(np.sqrt(norm2))*r)
            d=max(0.,dn(dotbox(w,h[i,:,s])[0]-pad))
            b=up(dotbox(w,h[j,:,s])[1]+pad)
            for index in range(4):
                eta=up(LEVELS[index]/100.)
                ds=max(0.,dn(d*dn(1.-eta)))
                bs=up(b*up(1.+eta))
                signal=max(0.,dn(dn(p[i]/PT)*max(0.,dn(ds*ds))))
                den=up(norm2+up(up(p[j]/PT)*up(bs*bs)))
                rate=logi(max(1.,dn(1.+max(0.,dn(signal/den)))),T,False)
                pair_logs[index]=dn(pair_logs[index]+rate)
        for index in range(4):
            totals[index]+=max(0,int(np.floor(pair_logs[index]*Q)))
    return totals/(Q*len(pairs)*np.log(2.))


def run(mode):
    with np.load(original.PRIVATE/(mode+'.npz')) as f:
        frames,early,later=f['frames'],f['early'],f['later']
    phase=pd.read_csv(OUT/f'round2_hardware_phase_{mode}.csv').set_index('frame')
    assert np.array_equal(frames,phase.index)
    data=pd.read_csv(OUT/f'payload_frames_{mode}.csv').query("status=='scored'").groupby('frame').agg(
        users=('user','nunique'),bits=('bits','sum'),errors=('bit_errors','sum'))
    assert (data.users==6).all() and (data.bits==5760).all() and len(data)==1488
    anchors=np.sum(abs(early[:256])**2,axis=2)/early.shape[2]
    cuts=np.quantile(anchors,[.25,.50,.75])
    assert np.all(np.diff(cuts)>0)
    by_band=np.zeros((4,5))
    by_frame=[]
    for k in range(256,len(frames)):
        f,h,y=int(frames[k]),early[k],later[k]
        old=phase.loc[f]
        assert original.solver.digest(h)==old.early_input_sha256 and original.solver.digest(y)==old.later_input_sha256
        n=h.shape[1]
        norm=np.sum(abs(h)**2,axis=1)
        assert (norm>0).all()
        c=np.sum(h.conj()*y,axis=1)/norm
        along=(abs(c)-1.)**2*norm/n
        off=np.sum(abs(y-c[:,None,:]*h)**2,axis=1)/n
        aligned=np.mean(abs(y*np.exp(-1j*np.angle(c))[:,None,:]-h)**2,axis=1)
        raw=np.mean(abs(y-h)**2,axis=1)
        assert np.allclose(aligned,along+off,rtol=1e-10,atol=1e-10)
        bands=np.searchsorted(cuts,norm/n)
        for b in range(4):
            mask=bands==b
            by_band[b]+=[mask.sum(),(norm[mask]/n).sum(),aligned[mask].sum(),along[mask].sum(),off[mask].sum()]
        pairs,p,w=original.solver.make_action(h,*np.triu_indices(6,1),'subgrad')
        bound=floors(h,p,pairs,w,old.qP,original.T)
        assert abs(bound[0]-old.LP)<1e-9 and (np.diff(bound)<=1e-9).all()
        if bool(old.hitP):
            assert bound[0]<=old.later_rate+1e-9
        row=dict(mode=mode,frame=f,n_vectors=h.shape[0]*h.shape[2],streams=n,raw_power=raw.mean(),
                 aligned_power=aligned.mean(),gain_power=along.mean(),orthogonal_power=off.mean(),
                 early_power=(norm/n).mean(),six_user_bit_errors=None,six_user_bits=None)
        row.update({f'floor_eta_{int(v)}pct':float(x) for v,x in zip(LEVELS,bound)})
        if f in data.index:
            row.update(six_user_bit_errors=int(data.loc[f,'errors']),six_user_bits=int(data.loc[f,'bits']))
        by_frame.append(row)
    df=pd.DataFrame(by_frame)
    df['six_user_bit_errors']=df['six_user_bit_errors'].astype('Int64')
    df['six_user_bits']=df['six_user_bits'].astype('Int64')
    df.to_csv(OUT/f'r3_pilot_{mode}.csv',index=False)
    bands=pd.DataFrame(by_band,columns=['vectors','sum_early','sum_aligned','sum_gain','sum_orthogonal'])
    bands.insert(0,'mode',mode)
    bands['band']=np.arange(1,5)
    bands['lower_cut']=[-np.inf,*cuts]
    bands['upper_cut']=[*cuts,np.inf]
    assert int(bands.vectors.sum())==18*len(df)
    bands.to_csv(OUT/f'r3_pilot_bands_{mode}.csv',index=False)
    paired=df.dropna(subset=['six_user_bit_errors'])
    correlation=paired.aligned_power.corr(paired.six_user_bit_errors.astype(float),method='spearman')
    print(mode,len(df),'powers',df[['raw_power','aligned_power','gain_power','orthogonal_power']].mean().to_dict(),
          'orthogonal share',df.orthogonal_power.sum()/df.aligned_power.sum(),
          'quartile aligned means',(bands.sum_aligned/bands.vectors).tolist(),
          'floors',df.filter(like='floor_eta_').median().tolist(),'matched',len(paired),'rank correlation',correlation,flush=True)


if __name__=='__main__':
    with threadpool_limits(1):
        run(sys.argv[1])
