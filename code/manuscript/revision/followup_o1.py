"""Equal-budget O1 refinement of competing pair-tone boxes at frozen prices."""
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

import round2_refinement as ref


def candidates(H, beta, unavailable, I, J):
    priced = H-beta
    priced[unavailable] = -(2**55)
    tone = priced.argmax(axis=1)
    weight = priced[np.arange(len(I)),tone]
    assert np.all(weight>-(2**47))
    matching, _, _, _ = ref.polish.match(32,I,J,weight)
    edges = ref.polish.edgeid(32,*matching.T)
    return edges,tone


def run():
    rows = []
    for block in range(64):
        h,_ = ref.normalized(ref.source('O1_60',block),32,10)
        old,_,_ = ref.polish.solve(h)
        ref.verify.replay(h,old)
        base,_,I,J,lam,initial = ref.polish.table(h)
        g,G,rho,_,_ = ref.polish.endpoints(h,0.)
        root,pen = ref.polish.cached_roots(g,G,rho,I,J,ref.polish.T)
        anchor = np.clip(1/max(lam,1)-1/np.maximum(G,1e-280),.05,.2)
        parent = ref.polish.priced(g,G,rho,I,J,ref.polish.T,root,pen,lam,anchor)
        ref.subdivide(parent,initial,g,G,rho,I,J,ref.polish.T,lam,4)
        assert np.array_equal(np.ceil(parent*ref.polish.Q).astype('int64'),base)
        beta=np.asarray(old['beta'])
        raw_order=np.argsort(-base,axis=1,kind='stable')
        order=np.argsort(-(base-beta),axis=1,kind='stable')
        action=ref.polish.edgeid(32,*np.asarray(old['pair']).T)*16+np.arange(16)
        for policy in ('static','adaptive'):
            H=parent.copy()
            ticks=base.copy()
            used=np.zeros_like(base,dtype=bool)
            first,_=candidates(ticks,beta,used,I,J)
            for j in range(4):
                if policy=='static':
                    es,ts=first,order[first,j]
                else:
                    es,tones=candidates(ticks,beta,used,I,J)
                    ts=tones[es]
                assert not used[es,ts].any()
                used[es,ts]=True
                ref.subdivide(H,es*16+ts,g,G,rho,I,J,ref.polish.T,lam,16)
                ticks=np.ceil(H*ref.polish.Q).astype('int64')
            chosen=np.flatnonzero(used)
            all_entries=np.union1d(initial,chosen)
            assert len(chosen)==64 and np.all(ticks<=base)
            result=ref.frozen_receipt(old,ticks,I,J,all_entries)
            original=ref.verify.leaves
            def replay(table,selected,gg,GG,rr,ii,jj,tt,ll):
                assert np.array_equal(selected,all_entries)
                original(table,initial,gg,GG,rr,ii,jj,tt,ll)
                ref.subdivide(table,chosen,gg,GG,rr,ii,jj,tt,ll,16)
            try:
                ref.verify.leaves=replay
                ref.verify.replay(h,result)
            finally:
                ref.verify.leaves=original
            er,tc=np.unravel_index(chosen,base.shape)
            rows.append(dict(block=block,policy=policy,entries=len(chosen),children_per_entry=256,
                             outside_unpriced_top_two=int((raw_order[er,:2]!=tc[:,None]).all(1).sum()),
                             outside_priced_top_two=int((order[er,:2]!=tc[:,None]).all(1).sum()),
                             off_action=int((~np.isin(chosen,action)).sum()),changed=int((ticks!=base).sum()),
                             baseline_gap=old['G'],gap=result['G'],input_sha256=ref.polish.digest(h),
                             table_sha256=ref.polish.digest(ticks),selected_entries=' '.join(map(str,chosen))))
        if block%8==7: print('checked O1',block+1,flush=True)
    table=pd.DataFrame(rows)
    assert len(table)==128
    table.to_csv(Path(__file__).resolve().parents[1]/'supplementary/data/followup_o1.csv',index=False)
    print(table.groupby('policy')[['gap','baseline_gap','off_action','outside_unpriced_top_two','outside_priced_top_two','changed']].median().to_string(),flush=True)


if __name__=='__main__':
    with threadpool_limits(1):
        run()
