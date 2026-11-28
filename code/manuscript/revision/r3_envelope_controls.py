"""Time the three O1 refinement kernels and compare small cases with existing physical oracles."""
import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from r3_power_envelope import OUT, cap_table, ref


def timing():
    prior=pd.read_csv(OUT/'r3_o1_envelope.csv').set_index(['block','boxes_per_entry'])
    rows=[]
    for b in range(64):
        h,_=ref.normalized(ref.source('O1_60',b),32,10)
        base,_,I,J,lam,_=ref.polish.table(h)
        g,G,r,_,_=ref.polish.endpoints(h,0.)
        entries=np.arange(base.size)
        parent=base/ref.polish.Q
        def evaluate(method,H):
            if method=='mixed_16':
                ref.subdivide(H,entries,g,G,r,I,J,ref.polish.T,lam,4)
            else:
                cap_table(H,g,G,r,I,J,ref.polish.T,lam,1 if method=='corner_1' else 4)
        methods=['mixed_16','corner_1','corner_16']
        if b==0:
            for method in methods:
                evaluate(method,parent.copy())
        for rep in range(3):
            start=(b+rep)%3
            for slot,method in enumerate(methods[start:]+methods[:start]):
                H=parent.copy()
                t=time.perf_counter_ns()
                evaluate(method,H)
                elapsed=time.perf_counter_ns()-t
                ticks=np.ceil(H*ref.polish.Q).astype('int64')
                digest=ref.polish.digest(ticks)
                if method=='mixed_16':
                    assert np.array_equal(ticks,base)
                else:
                    assert digest==prior.loc[(b,1 if method=='corner_1' else 16),'table_sha256']
                rows.append(dict(block=b,repeat=rep+1,position=slot+1,method=method,
                                 kernel_ms=elapsed/1e6,table_sha256=digest))
        if b%8==7: print('Timed',b+1,flush=True)
    data=pd.DataFrame(rows)
    data.to_csv(OUT/'r3_o1_timing.csv',index=False)
    print(data.groupby(['block','method']).kernel_ms.median().groupby('method').quantile([.5,.95]),flush=True)


def small():
    previous=pd.read_csv(Path(__file__).parent/'round2_data/o1_small_references.csv').set_index(['block','k'])
    rows=[]
    for b in range(64):
        raw=ref.source('O1_60',b)
        for k in (2,4):
            h,_=ref.normalized(raw,k,10)
            old,_,_=ref.polish.solve(h)
            archived=previous.loc[(b,k)]
            assert ref.polish.digest(h)==archived.input_sha256
            base,_,I,J,lam,initial=ref.polish.table(h)
            g,G,r,_,_=ref.polish.endpoints(h,0.)
            H=base/ref.polish.Q
            cap_table(H,g,G,r,I,J,ref.polish.T,lam,4)
            ticks=np.ceil(H*ref.polish.Q).astype('int64')
            all_entries=np.arange(base.size)
            receipt=ref.frozen_receipt(old,ticks,I,J,all_entries)
            saved=ref.verify.leaves
            def replay(table,sel,gg,GG,rr,ii,jj,tt,ll):
                assert np.array_equal(sel,all_entries)
                saved(table,initial,gg,GG,rr,ii,jj,tt,ll)
                cap_table(table,gg,GG,rr,ii,jj,tt,ll,4)
            try:
                ref.verify.leaves=replay
                ref.verify.replay(h,receipt)
            finally:
                ref.verify.leaves=saved
            scale=int(receipt['den'])*(k/2)*np.log(2)
            U=int(receipt['U'])/scale
            assert U>=archived.V_lo-1e-10 and U<=archived.U+1e-10
            rows.append(dict(block=b,k=k,input_sha256=archived.input_sha256,
                             old_upper=archived.U,new_upper=U,physical_lo=archived.V_lo,physical_hi=archived.V_hi,
                             old_gap=old['G'],new_gap=receipt['G'],table_sha256=ref.polish.digest(ticks)))
    data=pd.DataFrame(rows)
    data.to_csv(OUT/'r3_o1_physical.csv',index=False)
    print(data.groupby('k')[['old_gap','new_gap']].median(), 'all reference uppers covered',int((data.new_upper>=data.physical_hi).sum()),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task',choices=('timing','small'))
    with threadpool_limits(1):
        (timing if parser.parse_args().task=='timing' else small)()
