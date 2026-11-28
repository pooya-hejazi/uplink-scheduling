"""Calculate the simulation summaries and draw their four figures from frozen records."""
from pathlib import Path
import hashlib
import json

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = HERE / "data"
FIGURES = HERE / "figures"
FAMILIES = ("A", "B", "C", "UMa")
METHODS = ("legacy", "det", "standalone", "hybrid")
LABELS = {"legacy": "Subgradient baseline", "det": "Deterministic search", "standalone": "Network only", "hybrid": "Learned warm start"}
COLORS = dict(zip(METHODS, ("#7b8091", "#175d83", "#b66b27", "#157b70")))
SOURCES = {}
MANIFESTS = {}
for gate in ("Gate_2", "Gate_2B", "Gate_3"):
    manifest = ROOT / gate / "SHA256SUMS"
    MANIFESTS.update({name.replace("\\", "/"): digest for digest, name in
                      (line.split(None, 1) for line in manifest.read_text().splitlines() if line.strip())})


def checked(name):
    path = ROOT / name
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    assert actual == MANIFESTS[name], name
    SOURCES[name] = actual
    return path


def read(name):
    return pd.read_csv(checked(name))


def csv(name, frame):
    frame.to_csv(DATA / ("sim_" + name + ".csv"), index=False)


def quantiles(series):
    return np.quantile(series, [.05, .5, .95])


def save(fig, name):
    name={"sfig1":"sfig3","sfig2":"sfig4","sfig3":"sfig2","sfig4":"sfig1"}[name]
    for index, ax in enumerate(fig.axes):
        old=ax.get_title()
        if 'rho' in old or '\u03c1' in old:
            ax.text(.97,.06,old.split(' ',1)[-1],transform=ax.transAxes,ha='right',fontsize=7)
        ax.set_title(chr(97+index),loc='left',fontweight='bold')
        ax.set_title('')
    fig.savefig(FIGURES / (name + ".pdf"), bbox_inches="tight", pad_inches=.06)
    with plt.rc_context({"svg.fonttype":"none"}):
        fig.savefig(FIGURES/(name+".svg"),bbox_inches="tight",pad_inches=.06)
    plt.close(fig)


def main():
    DATA.mkdir(exist_ok=True)
    FIGURES.mkdir(exist_ok=True)
    for name in ("Gate_2/network.py", "Gate_2/teachers.py", "Gate_2/solver.py",
                 "Gate_2/train_gpu.py", "Gate_2B/polish.py", "Gate_2B/learn.py",
                 "Gate_2B/campaign.py", "Gate_3/structure.py", "Gate_3/grid.py",
                 "Gate_3/baselines.py", "Gate_3/matrix_methods.py", "Gate_3/ablations.py"):
        checked(name)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.titlesize": 9,
                         "axes.labelsize": 8, "legend.fontsize": 7, "axes.spines.top": False,
                         "axes.spines.right": False, "pdf.fonttype": 42, "lines.linewidth": 1.15})
    decisions = read("Gate_3/results/block_decisions.csv")
    times = read("Gate_3/results/times.csv")
    grid = read("Gate_3/results/sensitivity_grid.csv")
    ledger = read("Gate_3/results/conflict_attribution.csv")
    transition = read("Gate_3/results/transition.csv")
    load = read("Gate_3/results/load_sensitivity.csv")
    teachers = read("Gate_2/teachers/manifest.csv")
    validation = read("Gate_2B/results/validation.csv")
    freeze = json.loads(checked("Gate_2B/results/freeze.json").read_text())
    assert (len(decisions), len(times), len(grid), len(transition), len(teachers)) == (4096, 12288, 13824, 1152, 4096)
    assert teachers.groupby("K").size().to_dict() == {8:1368, 16:1364, 32:1364}
    assert (teachers.num_visited.sum(), teachers.strict_priority_comparisons.sum()) == (57296,56571)
    assert not grid.duplicated(["family", "block", "k", "db"]).any()
    assert set(grid.method) == {"det"}
    assert len(grid[grid.campaign == "native"]) == len(grid[grid.campaign == "analytic"]) == 6144
    assert len(grid[grid.campaign == "ray"]) == 1536
    assert np.allclose(grid[["term1", "term2", "term3", "term4"]].sum(axis=1), grid.G, atol=2e-12)
    assert np.allclose(transition[["term1", "term2", "term3", "term4"]].sum(axis=1), transition.total, atol=2e-12)
    assert transition.dominant.sum() == 0 and transition.total.max() < 3
    stage_fields = ["total_ns", "enclosure_ns", "dual_ns", "primal_ns", "neural_ns", "gpu_ms", "serialize_ns"]
    block_times = times.groupby(["family", "block", "k", "method"])[stage_fields].median().reset_index()
    for field in stage_fields:
        if field.endswith("_ns"):
            block_times[field.replace("_ns", "_ms")] = block_times[field] / 1e6
    primary = decisions.merge(block_times, on=["family", "block", "k", "method"], validate="one_to_one")
    assert np.allclose(primary.ms, primary.total_ms)
    assert np.array_equal(primary.ok, ((primary.G <= .15) & (primary.ms <= primary.k.map({32: 250, 64: 1000}))).astype(int))
    assert decisions.groupby(["k", "method"]).ok.sum().to_dict() == {
        (32, "det"): 506, (32, "hybrid"): 512, (32, "legacy"): 359, (32, "standalone"): 303,
        (64, "det"): 504, (64, "hybrid"): 509, (64, "legacy"): 294, (64, "standalone"): 340}
    summaries = []
    for k in (32, 64):
        for family in FAMILIES:
            for method in METHODS:
                part = primary[(primary.k == k) & (primary.family == family) & (primary.method == method)]
                assert len(part) == 128
                row = dict(k=k, family=family, method=method, n=len(part), hits=int(part.ok.sum()))
                for field in ["G", "total_ms", "enclosure_ms", "dual_ms", "primal_ms", "neural_ms", "gpu_ms", "serialize_ms"]:
                    row.update({field + "_" + name: value for name, value in zip(("p05", "p50", "p95"), quantiles(part[field]))})
                summaries.append(row)
    summary = pd.DataFrame(summaries)
    csv("primary_profiles", summary)
    csv("primary_blocks", primary)
    csv("primary_timed_calls", times)
    csv("sensitivity_cells", grid)
    csv("optimized_ledger", ledger)
    csv("fixed_policy_selectivity", transition)
    csv("teacher_records", teachers)
    teacher_summary = teachers.groupby(["K", "db"]).agg(n=("id", "size"),
        median_gap=("G", "median"), median_teacher_ns=("teacher_ns", "median"),
        visited=("num_visited", "sum"), comparisons=("strict_priority_comparisons", "sum")).reset_index()
    csv("teacher_summary", teacher_summary)
    seed_rows = []
    for seed in (1729, 2718, 3141):
        record = json.loads(checked(f"Gate_2B/results/seed_{seed}.json").read_text())
        vals = validation[validation.seed == seed]
        assert len(vals) == 256 and record["epochs"] == 15 and record["per_epoch"] == 4096
        score = next(r for r in freeze["scores"] if r["seed"] == seed)
        assert np.isclose(score["ecdf"], (vals.G.to_numpy()[:, None] <= np.array([.02, .05, .10, .15])).mean())
        seed_rows.append(dict(seed=seed, selected=int(seed == freeze["seed"]), validation_ecdf=score["ecdf"],
            validation_median_gap=score["median_G"], validation_median_ms=score["median_ms"],
            updates=record["optimizer_steps"], first_loss=record["loss"][0], final_loss=record["loss"][-1],
            training_seconds=record["seconds"]))
    seeds = pd.DataFrame(seed_rows)
    csv("seed_selection", seeds)
    csv("validation_records", validation)
    ablations = pd.concat([read(p.relative_to(ROOT).as_posix()) for p in sorted((ROOT/"Gate_3/results/ablations").glob("*.csv"))], ignore_index=True)
    assert len(ablations) == 3584 and not ablations.duplicated(["family", "block", "mode"]).any()
    csv("component_swaps", ablations)
    ablation_summary = ablations.groupby(["mode", "family"]).G.median().unstack("family")
    # Single-call grid and component-assembled neural timings remain separate cohorts.
    controls = pd.concat([read(p.relative_to(ROOT).as_posix())
        for group in ("native", "analytic", "ray")
        for p in sorted((ROOT/f"Gate_3/results/controls_{group}").glob("*.csv"))], ignore_index=True)
    extra = pd.concat([read(p.relative_to(ROOT).as_posix())
        for p in sorted((ROOT/"Gate_3/results/matrix_methods").glob("*.csv"))], ignore_index=True)
    complete = pd.concat([
        grid[["family", "block", "k", "db", "method", "G", "Lbit", "Ubit", "total_ns"]].rename(
            columns={"Lbit": "L", "Ubit": "U"}).assign(ms=grid.total_ns/1e6, timing_cohort="single_call_grid"),
        controls.assign(timing_cohort="single_call_classical"),
        extra.rename(columns={"component_ms": "ms"}).assign(timing_cohort="assembled_shared_proposal"),
        decisions[decisions.method != "det"].rename(columns={"ok": "primary_pass"}).assign(
            db=10, timing_cohort="three_repeat_primary")
    ], ignore_index=True)
    assert len(complete) == 96768 and not complete.duplicated(["family", "block", "k", "db", "method"]).any()
    assert complete.G.notna().all() and (complete.G >= 0).all()
    counts = complete.groupby(["family", "block", "k", "db"]).size()
    assert len(counts) == 13824 and (counts == 7).all()
    campaign = grid.set_index("family").campaign.to_dict()
    complete["campaign"] = complete.family.map(campaign)
    csv("sensitivity_methods", complete)
    grouped = complete.groupby(["campaign", "family", "k", "db", "method", "timing_cohort"])
    grid_summary = grouped.agg(n=("G", "size"), gap_p05=("G", lambda s:s.quantile(.05)),
        gap_p50=("G", "median"), gap_p95=("G", lambda s:s.quantile(.95)), median_ms=("ms", "median")).reset_index()
    csv("sensitivity_summary", grid_summary)
    paired_load = load.merge(primary[["family", "block", "k", "method", "ms"]], on=["family", "block", "k", "method"],
                            validate="one_to_one").rename(columns={"ms": "primary_median_ms"})
    paired_load["shuffled_ms"] = paired_load.total_ns/1e6
    paired_load["ratio"] = paired_load.shuffled_ms/paired_load.primary_median_ms
    assert len(paired_load) == 416
    csv("shuffled_load", paired_load)
    exact = grid.query("campaign=='native' and k==16 and db==10")
    assert len(exact) == 512 and (exact.loss <= exact.posterior+1e-12).all()
    csv("exact_dp_profiles", exact)

    fig, axes = plt.subplots(2, 4, figsize=(7, 3.8), sharex=True, sharey=True, layout="constrained")
    for row, k in enumerate((32, 64)):
        for col, family in enumerate(FAMILIES):
            ax = axes[row, col]
            for method in METHODS:
                values = primary[(primary.k == k) & (primary.family == family) & (primary.method == method)]
                x = np.sort(values.loc[values.ms <= (250 if k == 32 else 1000), "G"])
                ax.step(x, np.arange(1,len(x)+1)/128, where="post", label=LABELS[method], color=COLORS[method])
            ax.axvline(.15, color="#444444", lw=.7, ls=":")
            ax.set(xlim=(0,.4), ylim=(0,1.03), title=f"{family if family=='UMa' else 'CDL-'+family}, {k} users")
            if col == 0:ax.set_ylabel("Fraction of 128 blocks")
            if row == 1:ax.set_xlabel("Gap (bit/s/Hz)")
    axes[0,0].legend(loc="lower right", fontsize=6)
    save(fig, "sfig1")
    fig, axes = plt.subplots(1, 3, figsize=(7, 2.8), layout="constrained")
    stage_names = ["enclosure_ms", "dual_ms", "primal_ms", "neural_ms", "gpu_ms"]
    for ax, k in zip(axes[:2], (32,64)):
        for j, method in enumerate(METHODS):
            part = primary[(primary.k == k) & (primary.method == method)]
            x = np.arange(5)+(j-1.5)*.16
            qs = np.array([quantiles(part[s]) for s in stage_names])
            positive = qs[:,1] > 0
            ax.errorbar(x[positive], qs[positive,1], yerr=[qs[positive,1]-qs[positive,0],
                        qs[positive,2]-qs[positive,1]],
                        fmt="o", ms=2.2, lw=.7, color=COLORS[method], label=LABELS[method])
        ax.set(yscale="log", xticks=range(5), xticklabels=["Box","Dual","Primal","Host NN","GPU"],
               title=f"{k} users", ylabel="Stage time (ms)")
        ax.tick_params(axis="x", labelsize=6.5, rotation=30)
    ax = axes[2]
    for k, marker, offset in [(32,"o",-.10),(64,"s",.10)]:
        for j,method in enumerate(METHODS):
            qs = quantiles(paired_load[(paired_load.k == k) & (paired_load.method == method)].ratio)
            ax.errorbar(j+offset,qs[1],yerr=[[qs[1]-qs[0]],[qs[2]-qs[1]]],fmt=marker,ms=3,
                        color=COLORS[method],lw=.8)
    ax.axhline(1,color="#444444",ls=":",lw=.7)
    ax.set(yscale="log",xticks=range(4),xticklabels=["Subgradient baseline","Deterministic search","Network only","Learned warm start"],ylabel="Shuffled / primary time",
           title="52 paired blocks")
    ax.tick_params(axis="x", labelsize=6.5, rotation=30)
    plt.setp(ax.get_xticklabels(), rotation=35, ha="right", rotation_mode="anchor")
    axes[0].legend(fontsize=5.7,loc="upper left")
    save(fig, "sfig2")
    fig = plt.figure(figsize=(7,5.2),layout="constrained")
    layout = fig.add_gridspec(3,4)
    axes = np.array([[fig.add_subplot(layout[row,col]) for col in range(4)] for row in range(2)])
    term_colors = ["#244a70","#007e83","#c6682e","#7967a6"]
    for row,k in enumerate((32,64)):
        for col,family in enumerate(FAMILIES):
            ax=axes[row,col]
            means=grid[(grid.campaign == "native") & (grid.k == k) & (grid.family == family)].groupby("db")[["term1","term2","term3","term4"]].mean()
            bottom=np.zeros(4)
            for j,color in enumerate(term_colors):
                ax.bar(np.arange(4),means.iloc[:,j],bottom=bottom,color=color,width=.7,label=f"$T_{j+1}$")
                bottom+=means.iloc[:,j].to_numpy()
            ax.set(xticks=range(4),xticklabels=["−5","0","10","20"],title=f"{family if family=='UMa' else 'CDL-'+family}, {k}")
            if col==0:ax.set_ylabel("Mean gap (bit/s/Hz)")
            if row==1:ax.set_xlabel("SNR (dB)")
    axes[0,0].set_ylim(top=axes[0,0].get_ylim()[1]*1.4)
    axes[0,0].legend(ncol=2,fontsize=6,loc="upper right")
    ax = fig.add_subplot(layout[2,:2])
    for field,color,label in [("total","#244a70","Frozen-action gap"),("term2","#007e83","Action component $T_2$"),("dc","#c6682e","Matching conflict")]:
        group=transition.groupby("t")[field]
        med=group.median()
        ax.plot(med.index,med,color=color,label=label)
        ax.fill_between(med.index,group.quantile(.25),group.quantile(.75),color=color,alpha=.12)
    ax.set(xlabel="Selectivity interpolation",ylabel="bit/s/Hz",title="Frozen sequential action, 16 users")
    ax.legend(fontsize=6,loc="upper left")
    ax = fig.add_subplot(layout[2,2:])
    ratios=transition.assign(action_ratio=transition.term2/transition.total,matching_ratio=transition.dc/transition.total)
    for field,color,label in [("action_ratio","#007e83","Action $T_2/G$"),("matching_ratio","#c6682e","Matching conflict / $G$")]:
        group=ratios.groupby("t")[field]
        med=group.median()
        ax.plot(med.index,med,color=color,label=label)
        ax.fill_between(med.index,group.quantile(.25),group.quantile(.75),color=color,alpha=.12)
    ax.axhline(.5,color="#444444",ls=":",lw=.7)
    ax.set(xlabel="Selectivity interpolation",ylabel="Fraction of interval",ylim=(0,1),title="Different pairings in numerator")
    ax.legend(fontsize=6,loc="upper left")
    save(fig,"sfig3")
    fig,axes=plt.subplots(1,4,figsize=(7,2.2),sharey=True,layout="constrained")
    for ax,family in zip(axes,FAMILIES):
        part=exact[exact.family==family]
        ax.scatter(part.posterior,part.loss,s=7,alpha=.5,color="#157b70",edgecolors="none")
        end=max(part.posterior.max(),part.loss.max())*1.03
        ax.plot([0,end],[0,end],ls=":",color="#444444",lw=.7)
        rho=spearmanr(part.posterior,part.loss).statistic
        ax.set(xlim=(0,end),title=f"{family if family=='UMa' else 'CDL-'+family}, ρ={rho:.2f}",xlabel="Posterior conflict")
    axes[0].set_ylabel("Exact table loss")
    axes[0].set_ylim(0, exact.loss.max()*1.08)
    save(fig,"sfig4")
    csv("source_hashes",pd.DataFrame([dict(path=k,sha256=v) for k,v in sorted(SOURCES.items())]))
    print("Verified 4,096 primary blocks, 12,288 timed calls, 13,824 grid cells and 96,768 method-cell records.")


if __name__ == "__main__":
    main()
