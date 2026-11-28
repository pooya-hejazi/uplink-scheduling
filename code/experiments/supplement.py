"""Calculate the tabular summaries of the fixed simulation and measured-channel experiments."""
from grid import *
import pandas as pd
import platform
from analyze import table as tabs
def finalize():
    guard()
    dest = root3 / 'results'
    tim = pd.read_csv(dest / 'times.csv')
    ablations = tabs(dest / 'ablations', '*.csv')
    ablations.groupby(['mode', 'family']).agg(median_G=('G','median'), n=('G','size')).to_csv(dest / 'ablation_summary.csv')
    # Merge all controls without deleting block failures or replacing outcomes.
    controls=[]
    for group in ['native','analytic','ray']:
        c=tabs(dest/('controls_'+group),'*.csv');expect={'native':18432,'analytic':18432,'ray':4608}[group];assert len(c)==expect,(group,len(c),expect)
        controls.append(c.assign(campaign=group))
    cc=pd.concat(controls);cc.groupby(['campaign','family','k','db','method']).agg(n=('G','size'),G=('G','median'),L=('L','median'),U=('U','median'),ms=('ms','median')).to_csv(dest/'classical_summary.csv')
    # Native unit is the topology, with common block IDs across every method, SNR and user count.
    load=pd.read_csv(dest/'load_sensitivity.csv');s=load.merge(tim.groupby(['family','block','k','method'],as_index=False).total_ns.median(),on=['family','block','k','method'],suffixes=('_shuffled','_original'));assert len(s)==416
    s['ratio']=s.total_ns_shuffled/s.total_ns_original;s.groupby(['k','method']).ratio.agg(['size','median','min','max']).to_csv(dest/'load_summary.csv')
    matrix=tabs(dest/'matrix_methods','*.csv');expected=3*(13824-512*2)
    assert len(matrix)==expected and not matrix.duplicated(['family','block','k','db','method']).any(),(len(matrix),expected)
    aa=tim[(tim.rep==0)&tim.method.isin(['legacy','standalone','hybrid'])].rename(columns={'Lbit':'L','Ubit':'U'});aa=aa.assign(component_ms=aa.total_ns/1e6)
    mm=pd.concat([matrix,aa[matrix.columns]],ignore_index=True);assert len(mm)==3*13824
    mm.groupby(['family','k','db','method']).agg(n=('G','size'),median_G=('G','median'),median_L=('L','median'),median_U=('U','median'),median_component_ms=('component_ms','median')).to_csv(dest/'paired_matrix_summary.csv')
    import scipy,numba,networkx,datetime
    train_s=sum(json.loads((home/'results'/f'seed_{s}.json').read_text())['seconds'] for s in evaluate.seeds)
    start=datetime.datetime.fromisoformat(json.loads((home/'results/gate2b_lock.json').read_text())['utc'])
    end=datetime.datetime.now(datetime.timezone.utc);wall_h=(end-start).total_seconds()/3600
    sizes=sum(p.stat().st_size for p in root3.rglob('*') if p.is_file())
    budget=dict(measured_at=end.isoformat(),GPU_training_seconds=train_s,elapsed_gate3_hours_including_acquisition_and_summaries=wall_h,gate3_retained_bytes=sizes,limits=dict(gpu_training_hours=24,elapsed_hours=120,scratch_GB=500),software=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__,numba=numba.__version__,networkx=networkx.__version__),processor=platform.processor(),platform=platform.platform(),measurement_scope='retained bytes, not peak disk occupancy; crop/serialization included in sensitivity details')
    writej(dest/'budget.json',budget)
    if (dest/'rice_field').is_dir():
        capture=sorted((dest/'rice_field').glob('*.csv'));data=pd.concat([pd.read_csv(v) for v in capture],ignore_index=True) if capture else pd.DataFrame()
        if len(data):
            data.groupby(['stratum','k']).agg(windows=('frame','size'),usable=('valid','sum'),useful=('ok','sum'),median_G=('G','median'),active_rf=('active','first')).to_csv(dest/'rice_field_summary.csv')
    print(f"Summarized {len(cc)} control cases and {len(mm)} paired method records.")


if __name__ == "__main__":
    finalize()
