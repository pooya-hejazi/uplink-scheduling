# Bounding the rate loss of individual paired wireless uplink schedules

Research software for computing and checking rate bounds for a wireless uplink in which two users share each tone. Each schedule has an achievable rate and a verified upper bound on the optimum under the stated channel and receiver model. Their difference bounds the schedule's rate loss, in bit/s/Hz.

Study authors are Pooya Hejazi, Masoud Sabaei and Zahra Shafiei. Masoud Sabaei is the corresponding author. Pooya Hejazi maintains the software and handles reproduction questions. [Maintainer](https://github.com/pooya-hejazi)

## Start with the included numerical records

The reference CPU environment is 64-bit Windows 11 with CPython 3.13.5. Clone this repository or download and extract its source ZIP. Start PowerShell in the repository root and keep the same shell open for the commands below. The checks use Python assertions, so run the interpreter with its default optimization setting.

```powershell
cd code
py -3.13 -m venv .venv
$python = (Resolve-Path .venv/Scripts/python.exe).Path
& $python -m pip install -r requirements.txt
& $python run.py verify-release
& $python run.py verify-math
& $python run.py verify-records
& $python run.py round2-summary
& $python run.py followup-check
& $python run.py reviewer3-check
& $python run.py figures
```

These seven commands use the files in the checkout. They run on the CPU without the experiment archives or original radio recordings. Run the file-integrity check before regenerating figures in your working copy.

| Command | What to check |
|---|---|
| `verify-release` | Computes the SHA-256 digest of each file listed in `REPOSITORY_SHA256SUMS` and checks it against the distributed revision. |
| `verify-math` | Recomputes the rational fixtures, interval checks and Gaussian integrals. The last line reads `ALL REFERENCE FIXTURES PASSED`. |
| `verify-records` | Verifies the historical certificate JSON, both frozen manifests and each included evidence file. It reports how many historical entries were omitted from this distribution. |
| `round2-summary` | Writes `../results/round2/summary.json` and companion CSVs. The deterministic scheduler passes the nominal criteria on 506/512 topologies at 32 users and 504/512 at 64. Using the best verified ceiling on each topology, the zero-price schedule meets the rate threshold on 408, 395 and 426 of 512 at 16, 32 and 64 users. The iteration-matched comparison gives exact two-sided *P* = 0.0625 and 0.125 at 32 and 64 users. |
| `followup-check` | Reconstructs the chronological feedback decisions. HUB has 1,535 hits in 1,614 test frames and LO has 1,441 in 1,513. On 64 O1 ray-tracing tiles, adaptive refinement gives a smaller gap on 56 tiles, an equal gap on seven and a larger gap on one. |
| `reviewer3-check` | Checks the frame-matched pilot and receiver records and the tightened O1 rate bounds. All 64 fine-grid gaps improve, 14 satisfy the rate-only threshold of 0.15 bit/s/Hz, and 128 small-system physical enclosures pass. |
| `figures` | Rebuilds six figures from the included numerical inputs and writes PDF and SVG files to `../results/figures/`. Numerical values can be compared across runs even when plotting metadata changes the file hashes. |

Across 2,176 fixed-filter replays on Windows, the Anaconda and PyPI builds agreed to within 1.32e-12 bit/s/Hz. Some recomputed channel hashes differed. The distributed files and input archives have exact SHA-256 checksums.

The figure inputs and the per-frame, per-tile and timing records are available as CSVs. The `manuscript` directory name is retained for compatibility with the research scripts. [Figure inputs](code/manuscript/source_data/) · [Numerical records](code/manuscript/supplementary/data/) · [Analysis implementations](code/manuscript/revision/)

## Prepare a full experiment workspace

The five ZIP assets hold the frozen mathematical, channel, scheduler and validation records and the simulated arrays. The four historical experiment packages also include the technical reports and planning records archived with those experiments. Together the five ZIPs are 1,193,213,382 bytes. Allow at least 4 GB for the downloads and initial extraction, plus space for new results. The manifest gives each archive's name, size and SHA-256 digest. [Input release](https://github.com/pooya-hejazi/uplink-scheduling/releases/tag/reviewer-materials-2026-11-14) · [Input manifest](data/inputs.json)

Download the ZIPs into `data/inputs/` under the repository root. In a browser use the named release assets. With GitHub CLI, continue from `code/` as follows.

```powershell
gh release download reviewer-materials-2026-11-14 --repo pooya-hejazi/uplink-scheduling --pattern "*.zip" --dir ../data/inputs
& $python run.py verify-inputs
& $python run.py prepare
```

`prepare` verifies the archive hashes again, extracts the inputs into `../.work/` and copies the scientific code into the execution directories expected by the archived experiments. For a new repository revision or a fresh campaign, move the previous `.work/` aside before preparing. Reusing a workspace resumes completed blocks.

## Recompute simulated-channel results

Run the following stages from `code/` after preparation. They reconstruct rates and continuous-power references from archived inputs, evaluate upper bounds on the O1 tiles, then time the O1 bound calculations.

```powershell
& $python run.py reviewer-rates
& $python run.py reviewer-decomposition
& $python run.py round2-check
& $python run.py round3-bounds
& $python run.py verify-action-rates
& $python run.py seven-method-cost
& $python run.py followup-o1
& $python run.py reviewer3-enclosure
& $python run.py reviewer3-small
& $python run.py reviewer3-timing
```

`reviewer-refinement` and `round2-refinement` rerun the refinement sweeps. `round2-small-reference` enumerates all labelled schedules for the two- and four-user O1 references and can take several hours. `supplementary-figures` regenerates eight additional figures in `../results/supplementary_figures/`. Use `& $python run.py --help` to list the available stages. The O1 follow-up and enclosure programs write their per-tile records in `../.work/Gate_4/supplementary/data/`.

## Native matching, learned controls and timing

The native matching helper targets 64-bit Windows. To rebuild it, run `& $python run.py build-native` after preparation. It uses Zig 0.13.0 and LEMON 1.3.1. The first build downloads their source or tool archives. Training needs CUDA-enabled PyTorch. Native channel generation uses Sionna 2.2.0 with the 3GPP channel specification set to `19.2`. Launch `train` and `generate-training` with a Python interpreter that has the dependencies for that stage. The compute controls start a separate frozen inference worker. Set `GATE_GPU_PY` to the full path of its CUDA-enabled PyTorch interpreter.

```powershell
$env:GATE_GPU_PY = 'C:/path/to/cuda-environment/python.exe'
& $python run.py reviewer-compute
& $python run.py round2-time-control
```

The prepared workspace includes the original timing budgets of 38 and 63 iterations. To select budgets for your workstation, start a freshly prepared workspace, move `../.work/Gate_4/revision/round2_data/time_budget.json` to a backup, then run `round2-time-pilot` before `round2-time-control`. A saved budget is reused whenever that file exists. Timing depends on hardware and load. The deadline checks use 250 ms at 32 users and 1,000 ms at 64 users.

The O1 checks above use the archived ray tiles. To generate channels from the original DeepMIMO scenes, the standalone `channel_models/generate_ray.py` script reads the `O1_60` and `asu_campus1` directories below `DEEPMIMO_ROOT`. Set `DEEPMIMO_PYTHON_PATH` to the directory containing the legacy `DeepMIMOv3` Python package. Two optional archive utilities have additional dependencies. Training the separate MLP control in `experiments/ablations.py` uses scikit-learn (reference version 1.6.1), and RAM-mode acquisition in `channel_models/rice_fetch.py` uses psutil.

## Recompute the recorded-channel measurements

The repository provides derived numerical records. Obtain original recordings and transmitter reference files from their providers under the applicable access terms. Use the Rice distributed collection for the two chain-A captures below. The Argos survey and DeepMIMO provide the sources for the separate spatial-overlap and ray-scene experiments. [Rice distributed collection](https://renew.rice.edu/dataset-distributed.html) · [Argos survey](https://renew-wireless.org/dataset-argos.html) · [DeepMIMO](https://www.deepmimo.net/)

| Clock mode | Distributed line-of-sight capture filename |
|---|---|
| HUB | `trace-uplink-2022-11-14-2-42-48_1_64x6_0_63_chA.hdf5` |
| LO | `trace-uplink-2022-11-14-7-10-53_1_64x6_0_63_chA.hdf5` |

For six-user QPSK scoring, each capture needs its matching `ul_data_b_`, `ul_data_f_` and `ul_data_t_` transmitter files for users 0 through 5. Replace the example paths with the locations of your authorized copies.

```powershell
& $python run.py hardware-payload --mode HUB --capture 'D:/recordings/HUB/capture.hdf5' --references 'D:/recordings/HUB/sidecars'
& $python run.py hardware-payload --mode LO --capture 'D:/recordings/LO/capture.hdf5' --references 'D:/recordings/LO/sidecars'
& $python run.py lo-alignment --capture 'D:/recordings/LO/capture.hdf5'
```

The receiver checks the original file digest and transmitter reference conventions, then writes per-frame counts and controls in `../results/payload/`. Each mode has 1,488 scored frames and 8,570,880 uncoded bits. The expected bit-error counts are 5,084 for HUB and 3,182,737 for LO.

For pilot analysis, prepare the five experiment archives first. The decoder reads authenticated byte ranges from the source listed in the archived inventory and keeps reconstructed channels in the local workspace. Source access, an endpoint that supports byte ranges and matching acquisition identifiers are required.

```powershell
foreach ($mode in 'HUB','LO') {
    foreach ($task in 'hardware-decode','hardware-evaluate','round2-hardware','round3-hardware','followup-pilots','reviewer3-pilots') {
        & $python run.py $task --mode $mode
        if ($LASTEXITCODE) { throw "$task failed for $mode" }
    }
}
```

Each clock configuration contributed one acquisition. Pilot coverage describes the held-out pilot frames. The payload error counts describe six users sharing one recorded data slot. The captures contain no packet or CRC record for the scheduler's two-user choices.

## Version and integrity

Record the checkout's commit with `git rev-parse HEAD` when citing a reproduction. File digests identify the distributed revision, and the input hashes identify the archived experiments. Archival DOI registration is deferred until acceptance. Third-party software and source datasets retain their provider's terms. [Repository checksums](REPOSITORY_SHA256SUMS) · [Input checksums](data/INPUT_SHA256SUMS)
