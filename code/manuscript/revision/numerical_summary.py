"""Recalculate the scheduling summaries from scalar records."""

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from round2_summary import build as paired_rate_summaries, paired


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRIMARY = HERE.parent / "source_data/fig4_decisions.csv"
DEADLINES = {32: 250, 64: 1000}
PROFILES = ["A", "B", "C", "UMa"]
BASELINE_PRIMARY = {32: [126, 128, 128, 124], 64: [128, 128, 128, 120]}
BASELINE_COMMON = {16: [104, 123, 128, 53], 32: [105, 125, 128, 37],
                   64: [120, 128, 128, 50]}


def decisions(file, methods):
    frame = pd.read_csv(file)
    keys = ["k", "family", "block", "method"]
    if frame[keys + ["G", "ms", "ok"]].isna().any().any() or frame.duplicated(keys).any():
        raise ValueError(f"Missing or repeated topology/method in {file.name}")
    expected = pd.MultiIndex.from_product([DEADLINES, PROFILES, range(128), methods], names=keys)
    actual = pd.MultiIndex.from_frame(frame[keys])
    if len(actual) != len(expected) or not expected.isin(actual).all():
        raise ValueError(f"Incomplete native topology grid in {file.name}")
    deadlines = frame.k.map(DEADLINES)
    if deadlines.isna().any() or not np.isfinite(frame[["G", "ms"]]).all().all():
        raise ValueError(f"Invalid user count, gap or time in {file.name}")
    frame["pass"] = frame.G.le(0.15) & frame.ms.le(deadlines)
    if not np.array_equal(frame["pass"], frame.ok):
        raise ValueError(f"Recorded decisions disagree with the endpoints in {file.name}")
    return frame


def summarize_rows(frame, keys):
    return frame.groupby(keys).agg(n=("block", "size"), passes=("pass", "sum"),
                                    median_G=("G", "median"), median_ms=("ms", "median"))


def common_ceiling(file):
    rates = pd.read_csv(file)
    keys = ["k", "family", "block"]
    groups = rates.groupby(keys)
    if rates.duplicated(keys + ["method"]).any() or not groups.size().eq(7).all():
        raise ValueError("Expected seven distinct methods per topology")
    best = groups.U.transform("min")
    if (not np.allclose(best, rates.U_best, rtol=0, atol=2e-12)
            or not np.all(rates.L <= best + 2e-12)):
        raise ValueError("Inconsistent reported lower or upper endpoint")
    cold = rates.loc[rates.method == "cold"].copy()
    cold["own"] = cold.U - cold.L <= .15
    cold["common"] = cold.U_best - cold.L <= .15
    if (cold.own & ~cold.common).any():
        raise ValueError("Improved ceiling lost a passing topology")
    return cold.groupby(["k", "family"]).agg(n=("block", "size"),
                                            own=("own", "sum"), common=("common", "sum"))


def check_frozen(primary, ceilings, tests):
    for k, counts in BASELINE_PRIMARY.items():
        rows = primary.xs((k, "det"), level=("k", "method")).reindex(PROFILES)
        if rows.n.tolist() != [128] * 4 or rows.passes.tolist() != counts:
            raise ValueError(f"Frozen primary result differs at K={k}")
    for k, counts in BASELINE_COMMON.items():
        rows = ceilings.loc[k].reindex(PROFILES)
        if (rows.n.tolist() != [128] * 4 or rows.own.tolist() != [0] * 4
                or rows.common.tolist() != counts):
            raise ValueError(f"Frozen common-ceiling result differs at K={k}")
    expected = [[512, 507, 0, 5, 0, .0625], [512, 505, 0, 4, 3, .125]]
    cols = ["n", "both_pass", "control_only", "treatment_only", "neither", "exact_two_sided_p"]
    for test in tests:
        if test.set_index("k").reindex([32, 64])[cols].values.tolist() != expected:
            raise ValueError("Frozen paired results differ")


def write_summaries(revision, primary_file, output, check_baseline):
    prior = revision / "reviewer_data"
    round2 = revision / "round2_data"
    primary = decisions(primary_file, ["legacy", "det", "hybrid", "standalone"])
    profiles = summarize_rows(primary, ["k", "method", "family"])
    totals = summarize_rows(primary, ["k", "method"])
    ceilings = common_ceiling(prior / "absolute_rates.csv")
    iteration = decisions(prior / "compute_blocks.csv", ["det", "extra", "hybrid"])
    timed = decisions(round2 / "time_control_blocks.csv", ["time", "hybrid"])
    it_test = paired(iteration, "extra", "hybrid", "first reviewer rerun")
    time_test = paired(timed, "time", "hybrid", "time-budget rerun")
    if check_baseline:
        check_frozen(profiles, ceilings, [it_test, time_test])

    paired_rate_summaries(prior, output)
    profiles.to_csv(output / "confirmed_by_profile.csv")
    totals.to_csv(output / "confirmed_by_size.csv")
    ceilings.to_csv(output / "common_ceiling_counts.csv")
    it_test.to_csv(output / "iteration_paired_tests.csv", index=False)
    time_test.to_csv(output / "time_control_paired_tests.csv", index=False)
    keys = ["k", "method"]
    iteration_summary = summarize_rows(iteration, keys)
    iteration_summary["iterations"] = iteration.groupby(keys).iterations.first()
    iteration_summary.to_csv(output / "iteration_summary.csv")
    time_summary = summarize_rows(timed, keys)
    time_groups = timed.groupby(keys)
    time_summary["median_L"] = time_groups.L.median()
    time_summary["median_U"] = time_groups.U.median()
    time_summary["iterations"] = time_groups.iterations.first()
    time_summary.to_csv(output / "time_control_summary.csv")

    depth = pd.read_csv(round2 / "o1_depth.csv", float_precision="round_trip")
    depth.groupby("children").agg(n=("block", "size"), median_G=("G", "median"),
                                  median_T4=("T4", "median"),
                                  median_changed=("changed_from_top32", "median")).to_csv(
                                      output / "o1_depth_summary.csv")
    hardware = pd.concat([pd.read_csv(round2 / f"hardware_comparison_{m}.csv") for m in ("HUB", "LO")])
    hardware.to_csv(output / "hardware_comparison.csv", index=False)
    result = {
        "gap_threshold": .15, "deadline_ms": DEADLINES,
        "checked_frozen_counts": check_baseline,
        "deterministic": totals.xs("det", level="method").to_dict(orient="index"),
        "common_ceiling": ceilings.groupby(level="k").sum().to_dict(orient="index"),
    }
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision-dir", type=Path, default=HERE)
    parser.add_argument("--primary-decisions", type=Path, default=PRIMARY)
    parser.add_argument("--output", type=Path, default=ROOT / "results/round2")
    parser.add_argument("--check-baseline", action="store_true",
                        help="Also check frozen counts when using custom inputs")
    args = parser.parse_args()
    revision, primary, output = (p.resolve() for p in
                                 (args.revision_dir, args.primary_decisions, args.output))
    if output.is_relative_to(revision) or output.is_relative_to(primary.parent):
        parser.error("Use a results directory outside the input directories")
    frozen = (revision == HERE and primary == PRIMARY)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        write_summaries(revision, primary, stage, args.check_baseline or frozen)
        for item in stage.iterdir():
            item.replace(output / item.name)
    print(output / "summary.json")


if __name__ == "__main__":
    main()
