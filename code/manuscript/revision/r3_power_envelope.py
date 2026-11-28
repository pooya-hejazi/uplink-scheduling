"""Correlation-aware upper bounds for all continuous pair powers on the 64 O1 tiles."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from numba import njit
from threadpoolctl import threadpool_limits

import round2_refinement as ref
from enclosures import dn, up, rxhi, logi, PLO, PHI

OUT=Path(__file__).resolve().parents[1]/'supplementary/data'


@njit(cache=True,fastmath=False)
def tangent_box(corners, prices_lo, T):
    # Proposed positive anchors need no accuracy guarantee. Each evaluated cap does.
    anchors=np.empty(10)
    anchors[:4]=corners
    count=4
    for i in range(4):
        for j in range(i):
            difference=prices_lo[i]-prices_lo[j]
            if difference!=0.:
                z=(corners[i]-corners[j])/difference
                if corners.min()<=z<=corners.max():
                    anchors[count]=z
                    count+=1
    bound=np.inf
    for i in range(count):
        z=anchors[i]
        worst=-np.inf
        for j in range(4):
            worst=max(worst,up(up(up(corners[j]/z)-1.)-prices_lo[j]))
        bound=min(bound,up(logi(z,T,True)+worst))
    return bound


@njit(cache=True,fastmath=False)
def cap_table(H,g,G,r,I,J,T,lam,steps):
    grid=np.linspace(PLO,PHI,steps+1)
    prices=np.empty((steps+1,steps+1))
    for u,a in enumerate(grid):
        for v,b in enumerate(grid):
            prices[u,v]=dn(lam*dn(a+b))
    f=np.empty_like(prices)
    c=np.empty(4)
    p=np.empty(4)
    for e in range(len(I)):
        i,j=I[e],J[e]
        for s in range(H.shape[1]):
            for u,a in enumerate(grid):
                for v,b in enumerate(grid):
                    ri=rxhi(G[i,s],g[j,s],r[e,s],a,a,b)
                    rj=rxhi(G[j,s],g[i,s],r[e,s],b,b,a)
                    f[u,v]=up(ri*rj)
            top=-np.inf
            for u in range(steps):
                for v in range(steps):
                    for du in range(2):
                        for dv in range(2):
                            c[2*du+dv]=f[u+du,v+dv]
                            p[2*du+dv]=prices[u+du,v+dv]
                    top=max(top,tangent_box(c,p,T))
            H[e,s]=min(H[e,s],top)


def run(limit=64):
    rows=[]
    archived=pd.read_csv(OUT/'followup_o1.csv').query("policy=='adaptive'").set_index('block')
    for block in range(limit):
        h,_=ref.normalized(ref.source('O1_60',block),32,10)
        old,_,_=ref.polish.solve(h)
        ref.verify.replay(h,old)
        base,_,I,J,lam,initial=ref.polish.table(h)
        g,G,r,_,_=ref.polish.endpoints(h,0.)
        root,pen=ref.polish.cached_roots(g,G,r,I,J,ref.polish.T)
        anchor=np.clip(1/max(lam,1)-1/np.maximum(G,1e-280),.05,.2)
        parent=ref.polish.priced(g,G,r,I,J,ref.polish.T,root,pen,lam,anchor)
        ref.subdivide(parent,initial,g,G,r,I,J,ref.polish.T,lam,4)
        assert np.array_equal(np.ceil(parent*ref.polish.Q).astype('int64'),base)
        entries=np.arange(base.size)
        sha=ref.polish.digest(h)
        assert sha==archived.loc[block,'input_sha256']
        for steps in (1,4):
            H=parent.copy()
            cap_table(H,g,G,r,I,J,ref.polish.T,lam,steps)
            ticks=np.ceil(H*ref.polish.Q).astype('int64')
            assert np.all(ticks<=base)
            result=ref.frozen_receipt(old,ticks,I,J,entries)
            saved=ref.verify.leaves
            def reconstructed(table,selected,gg,GG,rr,ii,jj,tt,ll):
                assert np.array_equal(selected,entries)
                saved(table,initial,gg,GG,rr,ii,jj,tt,ll)
                cap_table(table,gg,GG,rr,ii,jj,tt,ll,steps)
            try:
                ref.verify.leaves=reconstructed
                ref.verify.replay(h,result)
            finally:
                ref.verify.leaves=saved
            scale=int(result['den'])*16*np.log(2)
            rows.append(dict(block=block,boxes_per_entry=steps**2,entries=len(entries),
                             input_sha256=sha,table_sha256=ref.polish.digest(ticks),
                             lambda_price=lam,changed_entries=int(np.sum(ticks<base)),baseline_gap=old['G'],
                             prior_adaptive_gap=archived.loc[block,'gap'],gap=result['G'],
                             lower=int(result['L'])/scale,upper=int(result['U'])/scale,
                             local_term=int(result['terms'][3])/scale))
        if block%8==7: print('Replayed tiles',block+1,flush=True)
    df=pd.DataFrame(rows)
    if limit==64:
        df.to_csv(OUT/'r3_o1_envelope.csv',index=False)
    print(df.groupby('boxes_per_entry')[['gap','baseline_gap','prior_adaptive_gap','local_term']].median().to_string(),flush=True)


if __name__=='__main__':
    with threadpool_limits(1):
        run(int(sys.argv[1]) if len(sys.argv)>1 else 64)
