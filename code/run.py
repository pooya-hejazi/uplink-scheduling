"""Run the scientific analyses from the code directory."""
from pathlib import Path
import argparse,hashlib,json,os,re,shutil,subprocess,sys,zipfile

CODE=Path(__file__).resolve().parent
ROOT=CODE.parent
WORK=ROOT/'.work'
INPUTS=ROOT/'data/inputs'
LAYERS={'mathematics':'Gate_1','channel_models':'Gate_2','schedulers':'Gate_2B','experiments':'Gate_3','manuscript':'Gate_4'}

def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def verify_release():
    manifest = ROOT / 'REPOSITORY_SHA256SUMS'
    seen = set()
    for line in manifest.read_text(encoding='utf-8').splitlines():
        expected, name = line.split('  ', 1)
        path = (ROOT / name).resolve()
        if (not path.is_relative_to(ROOT) or path in seen
                or not re.fullmatch(r'[0-9a-f]{64}', expected)):
            raise ValueError(f'Invalid checksum entry: {name}')
        if not path.is_file() or digest(path) != expected:
            raise ValueError(f'Release file does not match its checksum: {name}')
        seen.add(path)
    if not seen:
        raise ValueError('Release checksum list is empty.')
    print(f'Verified {len(seen)} release files.', flush=True)


def verify_inputs():
    records=json.loads((ROOT/'data/inputs.json').read_text())
    for row in records:
        path=INPUTS/row['name']
        if not path.exists():raise FileNotFoundError(f'Download the public release asset to {path}; see README.md.')
        if digest(path)!=row['sha256']:raise ValueError('Input SHA-256 mismatch: '+row['name'])
    print('Verified all five input archives.',flush=True)
    return records

def prepare():
    records=verify_inputs()
    marker=WORK/'.prepared'
    edition = digest(ROOT/'REPOSITORY_SHA256SUMS')
    if marker.exists() and marker.read_text(encoding='utf-8').strip() != edition:
        raise RuntimeError('This .work was prepared for another release. Rename it to keep its results, then run prepare again.')
    if WORK.exists() and not marker.exists():
        raise RuntimeError('Incomplete .work directory: move it to a backup location before preparing again.')
    if not marker.exists():
        WORK.mkdir()
        for row in records:
            with zipfile.ZipFile(INPUTS/row['name']) as archive:
                for member in archive.infolist():
                    path=(WORK/member.filename).resolve()
                    if not path.is_relative_to(WORK.resolve()) or path.suffix.lower() in {'.h5','.hdf5','.iq'}:
                        raise ValueError('Unexpected archive member: '+member.filename)
                archive.extractall(WORK)
        (WORK/'output').mkdir(exist_ok=True)
        for row,layer in zip(records[:4],list(LAYERS.values())[:4]):
            dest=WORK/'output'/(layer+'_Deliverable_Package.zip')
            try:os.link(INPUTS/row['name'],dest)
            except OSError:shutil.copy2(INPUTS/row['name'],dest)
            dest.with_suffix('.sha256').write_text(row['sha256']+'  '+dest.name+'\n')
        for folder,layer in LAYERS.items():
            shutil.copytree(CODE/folder,WORK/layer,dirs_exist_ok=True)
        # Only local launch paths change; frozen archive bytes and algorithms stay intact.
        for path in WORK.glob('Gate_*/*.py'):
            original=path.read_text(encoding='utf-8')
            text=original.replace("GPU_PY='C:/ProgramData/anaconda3/envs/mmocr/python.exe'", "GPU_PY=__import__('os').environ.get('GATE_GPU_PY',sys.executable)")
            if path.name=='generate_ray.py':
                text=text.replace("base=Path('D:/PostDocProposal/PostDocPaper2')", "base=Path(__import__('os').environ.get('DEEPMIMO_ROOT','.'))")
                text=text.replace("base/'audit/frozen/S04-PREFLIGHT-A01/environment'", "Path(__import__('os').environ.get('DEEPMIMO_PYTHON_PATH','.'))")
                text=text.replace("base/'DeepMIMO_sena/O1_60'", "base/'O1_60'").replace("base/'research/reviewer-resolution-20261101/downloads/scene/asu_campus1'", "base/'asu_campus1'")
            if text!=original:path.write_text(text,encoding='utf-8')
        marker.write_text(edition+'\n', encoding='utf-8')
    print('Research execution workspace ready.',flush=True)

def run(script,args=(),cwd=None):
    env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
    subprocess.run([sys.executable,'-X','utf8',str(script),*map(str,args)],cwd=cwd or ROOT,env=env,check=True)

def main():
    tasks=['verify-release','verify-math','verify-records','verify-inputs','prepare','figures','supplementary-figures','reviewer-rates','reviewer-decomposition','reviewer-refinement','reviewer-compute','hardware-decode','hardware-evaluate','round2-summary','round2-time-pilot','round2-time-control','round2-refinement','round2-small-reference','round2-hardware','build-native','verify-scheduler','generate-training','train','confirmatory-test','summarize']
    tasks.extend(['round2-check', 'round3-hardware', 'round3-bounds', 'verify-action-rates'])
    tasks.extend(['hardware-payload', 'lo-alignment', 'seven-method-cost'])
    tasks.extend(['followup-check', 'followup-pilots', 'followup-o1'])
    tasks.extend(['reviewer3-check','reviewer3-pilots','reviewer3-enclosure','reviewer3-small','reviewer3-timing'])
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task',choices=tasks)
    parser.add_argument('--mode',choices=['HUB','LO'])
    parser.add_argument('--capture', type=Path, help='Original Rice distributed chain-A HDF5 file')
    parser.add_argument('--references', type=Path, help='Directory containing the six sets of transmitter reference files')
    a=parser.parse_args()
    if not __debug__:
        parser.error('Run without -O so the numerical checks are active.')
    manuscript=CODE/'manuscript'
    if a.task=='reviewer3-check':
        run(manuscript/'revision/check_r3.py')
        return
    if a.task=='reviewer3-pilots' and a.mode is None:
        parser.error('reviewer3-pilots requires --mode HUB or --mode LO')
    if a.task=='followup-check':
        run(manuscript/'revision/check_followup.py')
        return
    if a.task=='followup-pilots' and a.mode is None:
        parser.error('followup-pilots requires --mode HUB or --mode LO')
    if a.task in ('hardware-payload', 'lo-alignment'):
        if a.capture is None:
            parser.error(f'{a.task} requires --capture')
        output = ROOT/'results'/'payload'
        if a.task == 'hardware-payload':
            if a.mode is None or a.references is None:
                parser.error('hardware-payload requires --mode and --references')
            run(CODE/'channel_models/rice_payload.py',
                ['--mode', a.mode, '--capture', a.capture.resolve(), '--references', a.references.resolve(), '--output', output])
        else:
            output.mkdir(parents=True, exist_ok=True)
            run(CODE/'channel_models/rice_alignment_sensitivity.py',
                ['--capture', a.capture.resolve(), '--output', output/'lo_alignment_sensitivity.csv'])
        return
    if a.task=='verify-release':verify_release();return
    if a.task=='verify-math':run(CODE/'mathematics/verify_gate1.py');return
    if a.task=='verify-records':run(manuscript/'audit/verify_records.py');return
    if a.task=='verify-inputs':verify_inputs();return
    if a.task=='round2-summary':
        run(manuscript/'revision/numerical_summary.py')
        return
    if a.task=='figures':
        run(manuscript/'make_figures.py')
        shutil.copytree(manuscript/'figures',ROOT/'results/figures',dirs_exist_ok=True)
        return
    if (a.task.startswith('hardware-') or a.task in ('round2-hardware','round3-hardware')) and a.mode is None:parser.error('Hardware tasks require --mode HUB or --mode LO')
    prepare()
    (ROOT/'results').mkdir(exist_ok=True)
    if a.task=='prepare':return
    if a.task.startswith('reviewer3-'):
        revision=WORK/'Gate_4/revision'
        for path in (manuscript/'revision').glob('r3_*.py'):
            shutil.copy2(path,revision/path.name)
        destination=WORK/'Gate_4/supplementary/data'
        required={'reviewer3-enclosure':'followup_o1.csv','reviewer3-timing':'r3_o1_envelope.csv'}
        name=required.get(a.task)
        if name and not (destination/name).exists():
            shutil.copy2(manuscript/'supplementary/data'/name,destination/name)
        commands={'reviewer3-pilots':('r3_pilot_distortion.py',[a.mode]),
                  'reviewer3-enclosure':('r3_power_envelope.py',[]),
                  'reviewer3-small':('r3_envelope_controls.py',['small']),
                  'reviewer3-timing':('r3_envelope_controls.py',['timing'])}
        program,arguments=commands[a.task]
        run(revision/program,arguments,WORK)
        return
    if a.task in ('followup-pilots','followup-o1'):
        script='followup_pilots.py' if a.task=='followup-pilots' else 'followup_o1.py'
        target=WORK/'Gate_4/revision'/script
        shutil.copy2(manuscript/'revision'/script,target)
        run(target,[a.mode] if a.task=='followup-pilots' else [],WORK)
        return
    if a.task=='seven-method-cost':
        run(manuscript/'revision/seven_method_cost.py',
            [WORK/'Gate_3/results', manuscript/'supplementary/data/reviewer_absolute_rates.csv',
             ROOT/'results/seven_method_call_times.csv'])
        return
    if a.task=='verify-action-rates':
        target = WORK/'Gate_4/revision'
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(manuscript/'revision/action_bounds.py', target/'action_bounds.py')
        run(WORK/'Gate_4/revision/action_bounds.py', cwd=WORK)
        shutil.copytree(WORK/'Gate_4/revision/action_data', ROOT/'results/action_rates', dirs_exist_ok=True)
        return
    if a.task.startswith('round3-'):
        run(WORK/'Gate_4/revision/round3_diagnostics.py',[a.mode if a.task=='round3-hardware' else 'bounds'],WORK)
        dest=ROOT/'results/round3';dest.mkdir(parents=True,exist_ok=True)
        for path in (WORK/'Gate_4/revision/round3_data').glob('*'):
            if path.suffix in {'.csv','.json'}:shutil.copy2(path,dest/path.name)
        print('Third-round scalar diagnostics:',dest)
        return
    if a.task=='round2-check':run(WORK/'Gate_4/revision/round2_oracle.py',cwd=WORK);return
    research={'build-native':('Gate_2B/build_native.py',[]),'verify-scheduler':('Gate_2B/verify.py',[]),'generate-training':('Gate_2/generate_native.py',['fit','val','cal64']),'train':('Gate_2B/learn.py',['train']),'confirmatory-test':('Gate_2B/campaign.py',['final','test'])}
    if a.task in research:
        script,arguments=research[a.task];run(WORK/script,arguments,WORK);return
    if a.task=='summarize':
        for script in ['analyze.py','supplement.py']:run(WORK/'Gate_3'/script,cwd=WORK)
        return
    if a.task.startswith('round2-'):
        calls={'round2-time-pilot':('round2_compute.py',['tune']),
               'round2-time-control':('round2_compute.py',['run']),
               'round2-refinement':('round2_refinement.py',['refinement']),
               'round2-small-reference':('round2_refinement.py',['small','--limit','32768']),
               'round2-hardware':('round2_hardware.py',[a.mode])}
        script,arguments=calls[a.task]
        run(WORK/'Gate_4/revision'/script,arguments,WORK)
    elif a.task.startswith('reviewer-'):
        task=a.task.split('-',1)[1];task='sweep' if task=='refinement' else task
        run(WORK/'Gate_4/revision/reviewer_analysis.py',[task],WORK)
    elif a.task.startswith('hardware-'):
        run(WORK/'Gate_4/revision/reviewer_hardware.py',[a.task.split('-',1)[1],a.mode],WORK)
    elif a.task=='supplementary-figures':
        run(WORK/'Gate_4/supplementary/make_simulation_supp.py',cwd=WORK)
        run(WORK/'Gate_4/supplementary/make_physics_supp.py',cwd=WORK)
        # Argos plotting uses shipped scalar summaries; raw-source verification is a separate task.
        subprocess.run([sys.executable,'-c',"import sys;sys.path.insert(0,sys.argv[1]);import make_hardware_supp as m;m.renew();m.plot_argos(m.read(m.DATA/'hardware_argos_frames.csv'))",str(WORK/'Gate_4/supplementary')],cwd=WORK,check=True)
    result=ROOT/'results';result.mkdir(exist_ok=True)
    if a.task=='supplementary-figures':
        shutil.copytree(WORK/'Gate_4/supplementary/figures',result/'supplementary_figures',dirs_exist_ok=True)
    else:
        for path in (WORK/'Gate_4/revision/reviewer_data').glob('*'):
            if path.is_file() and path.suffix in {'.csv','.json'} and not re.fullmatch(r'(compute_(A|B|C|UMa)_\d+|refinement_\d+)\.csv',path.name):
                shutil.copy2(path,result/path.name)
        if a.task.startswith('round2-'):
            dest=result/'round2';dest.mkdir(exist_ok=True)
            for path in (WORK/'Gate_4/revision/round2_data').glob('*'):
                if path.suffix in {'.csv','.json'} and not re.fullmatch(r'(time_control_(A|B|C|UMa)_\d+|o1_(budget|depth|small)_\d+)\.csv',path.name):
                    shutil.copy2(path,dest/path.name)
    print('Scalar results / figures:',result)

if __name__=='__main__':main()
