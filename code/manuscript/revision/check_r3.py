"""Recalculate reviewer 3's published counts and statistics from the distributable scalars."""
import csv
import math
from pathlib import Path
from statistics import mean, median


def check(data):
    def rows(stem):
        with (data/(stem+'.csv')).open(encoding='utf-8-sig',newline='') as f:
            return list(csv.DictReader(f))

    def ranks(values):
        ordered=sorted(range(len(values)),key=values.__getitem__)
        ranked=[0.]*len(values)
        start=0
        while start<len(ordered):
            end=start+1
            while end<len(ordered) and values[ordered[start]]==values[ordered[end]]:
                end+=1
            for index in ordered[start:end]:
                ranked[index]=(start+1+end)/2
            start=end
        return ranked

    result={}
    for mode,n,m in [('HUB',1614,1486),('LO',1513,1385)]:
        frames=rows('r3_pilot_'+mode)
        reference={r['frame']:r for r in rows('round2_hardware_phase_'+mode) if r['split']=='test'}
        errors={}
        for r in rows('payload_frames_'+mode):
            if r['status']=='scored':
                counts=errors.setdefault(r['frame'],[0,0])
                counts[0]+=int(r['bit_errors'])
                counts[1]+=int(r['bits'])
        assert len(frames)==n and [r['frame'] for r in frames]==list(reference)
        paired=[]
        for r in frames:
            f=r['frame']
            assert math.isclose(float(r['gain_power'])+float(r['orthogonal_power']),float(r['aligned_power']),rel_tol=1e-10)
            floors=[float(r[f'floor_eta_{p}pct']) for p in (0,5,10,20)]
            assert floors==sorted(floors,reverse=True) and math.isclose(floors[0],float(reference[f]['LP']),abs_tol=1e-9)
            if f in errors:
                assert [int(r['six_user_bit_errors']),int(r['six_user_bits'])]==errors[f] and errors[f][1]==5760
                paired.append((float(r['aligned_power']),errors[f][0]/errors[f][1]))
            else:
                assert r['six_user_bit_errors']==r['six_user_bits']==''
        assert len(paired)==m
        x,y=[ranks(a) for a in zip(*paired)]
        x0,y0=mean(x),mean(y)
        rho=sum((a-x0)*(b-y0) for a,b in zip(x,y))/math.sqrt(sum((a-x0)**2 for a in x)*sum((b-y0)**2 for b in y))
        bands=rows('r3_pilot_bands_'+mode)
        assert [int(r['band']) for r in bands]==list(range(1,5))
        assert sum(float(r['vectors']) for r in bands)==18*n
        for col,stat in [('sum_aligned','aligned_power'),('sum_gain','gain_power'),('sum_orthogonal','orthogonal_power')]:
            assert math.isclose(sum(float(r[col]) for r in bands)/(18*n),mean(float(r[stat]) for r in frames),rel_tol=1e-10)
        aligned=sum(float(r['aligned_power']) for r in frames)
        share=sum(float(r['orthogonal_power']) for r in frames)/aligned
        assert round(100*share,1)=={'HUB':73.5,'LO':93.1}[mode] and round(rho,3)=={'HUB':.047,'LO':.029}[mode]
        result[mode]=dict(test_frames=n,common_frames=m,orthogonal_share=share,residual_BER_spearman=rho,
                          median_floors=[median(float(r[f'floor_eta_{p}pct']) for r in frames) for p in (0,5,10,20)])
    geometry=rows('r3_o1_envelope')
    previous={int(r['block']):r for r in rows('followup_o1') if r['policy']=='adaptive'}
    small=rows('r3_o1_physical')
    assert len(geometry)==128 and len(small)==128
    domains={(int(r['block']),int(r['boxes_per_entry'])):r for r in geometry}
    assert set(domains)=={(b,d) for b in range(64) for d in (1,16)}
    for (b,d),r in domains.items():
        assert r['input_sha256']==previous[b]['input_sha256'] and int(r['entries'])==7936
        assert len(r['table_sha256'])==64 and math.isclose(float(r['prior_adaptive_gap']),float(previous[b]['gap']))
        assert math.isclose(float(r['upper'])-float(r['lower']),float(r['gap']),abs_tol=1e-10)
    for r in small:
        assert float(r['physical_lo'])<=float(r['physical_hi'])<=float(r['new_upper'])<=float(r['old_upper'])+1e-10
    ledger=rows('r3_o1_timing')
    assert len(ledger)==576
    med={}
    for method in ('corner_1','corner_16','mixed_16'):
        local=[]
        for b in range(64):
            cell=[r for r in ledger if r['method']==method and int(r['block'])==b]
            assert sorted(int(r['position']) for r in cell)==[1,2,3] and sorted(int(r['repeat']) for r in cell)==[1,2,3]
            if method.startswith('corner_'):
                assert all(r['table_sha256']==domains[b,int(method.split('_')[1])]['table_sha256'] for r in cell)
            local.append(median(float(r['kernel_ms']) for r in cell))
        med[method]=median(local)
    fine=[domains[b,16] for b in range(64)]
    assert all(float(r['gap'])<float(r['prior_adaptive_gap']) for r in fine)
    rate_hits=sum(float(r['gap'])<=.15 for r in fine)
    assert rate_hits==14 and sum(float(r['prior_adaptive_gap'])<=.15 for r in fine)==3
    result['O1']=dict(tiles=64,smaller_than_previous_adaptive=64,rate_only_hits=rate_hits,
                      median_gap=median(float(r['gap']) for r in fine),small_physical_checks=128,kernel_ms=med)
    return result


if __name__=='__main__':
    print(check(Path(__file__).resolve().parents[1]/'supplementary/data'))
