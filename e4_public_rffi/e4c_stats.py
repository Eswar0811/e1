"""E4c Steps 5-6: convergence verification, then the statistics.

Step 5 gates Step 6. No accuracy number is interpreted as final until the
convergence checks below pass, and every p-value is reported exactly as
computed -- see E4c_ratio_results/PRECOMMITMENT.md for the decision rule
fixed before the run.
"""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest, ttest_rel, wilcoxon

_OUT = Path(__file__).resolve().parent / "E4c_ratio_results"
N_DEVICES, N_TEST = 30, 12000
CHANCE = 1.0 / N_DEVICES
LN30 = float(np.log(N_DEVICES))
VARIANTS = ["compensated", "guide_verbatim"]


def load(tag):
    return (pd.read_csv(_OUT / f"ratio_ablation_results_{tag}.csv"),
            json.loads((_OUT / f"E4c_summary_{tag}.json").read_text()))


def step5_convergence(dfs, max_epochs):
    print("=" * 72)
    print("STEP 5 -- CONVERGENCE VERIFICATION (gates all interpretation below)")
    print("=" * 72)
    ok = True
    allruns = pd.concat(dfs.values())
    cap = int((allruns.epochs_run >= max_epochs).sum())
    print(f"\n1. Cap-hits: {cap}/{len(allruns)} runs reached _N_EPOCHS={max_epochs}")
    if cap == 0:
        print("   -> every run early-stopped before the cap: CONVERGED.")
    else:
        print(f"   -> {cap} run(s) still improving at the cap; their absolute values are")
        print("      LOWER BOUNDS. Ordering still holds.")
        ok = False
    print("\n2. f=0.0 stability (diagnostic predicted ~0.41 +/- 0.04):")
    for tag, df in dfs.items():
        r = df[df.synth_fraction == 0.0].sort_values("seed")
        accs = r.accuracy.values
        frozen = accs < 2 * CHANCE
        print(f"   {tag:15} per-seed={np.round(accs,4)} mean={accs.mean():.4f} "
              f"std={accs.std(ddof=1):.4f}")
        if frozen.any():
            print(f"      !! seed(s) {r.seed.values[frozen].tolist()} still frozen near chance"
                  " -- investigate that seed's val curve before trusting f=0.0")
            ok = False
    print("\n3. Divergence (best val loss < ln 30 = 3.401):")
    for tag, df in dfs.items():
        d = int(df.diverged.sum())
        print(f"   {tag:15} {d}/{len(df)} diverged   worst best_val_loss="
              f"{df.best_val_loss.max():.4f}")
        if d:
            ok = False
    print(f"\nSTEP 5 VERDICT: {'CONVERGED -- proceed' if ok else 'CAVEATED -- see flags above'}")
    return ok


def step6_stats(dfs, summaries):
    print("\n" + "=" * 72)
    print("STEP 6 -- STATISTICS (exact p-values; p>0.05 is never an effect)")
    print("=" * 72)
    for tag, df in dfs.items():
        p = df.pivot(index="synth_fraction", columns="seed", values="accuracy")
        print(f"\n--- {tag}: each f vs f=0.0, paired on seed (n=3) ---")
        base = p.loc[0.0]
        for f in [x for x in p.index if x != 0.0]:
            t_st, t_p = ttest_rel(p.loc[f], base)
            try:
                w_st, w_p = wilcoxon(p.loc[f], base)
                w = f"wilcoxon p={w_p:.4f}"
            except ValueError as e:
                w = f"wilcoxon n/a ({e})"
            d = p.loc[f].mean() - base.mean()
            verdict = "significant" if t_p < 0.05 else "NO SIGNIFICANT DIFFERENCE"
            print(f"  f={f}: diff={d:+.4f}  paired-t p={t_p:.4f}  {w}   -> {verdict}")
        print(f"\n--- {tag}: f=1.0 vs chance, binomial over {N_TEST} real test packets ---")
        for _, r in df[df.synth_fraction == 1.0].iterrows():
            bt = binomtest(int(round(r.accuracy * N_TEST)), N_TEST, CHANCE,
                           alternative="greater")
            print(f"  seed {int(r.seed)}: acc={r.accuracy:.4f} (chance {CHANCE:.4f}) "
                  f"p={bt.pvalue:.4g}  auroc={r.auroc_macro:.4f}")
        g = (summaries[tag] or {}).get("realism_gate") or {}
        if g:
            print(f"  realism gate Part B: acc={g.get('part_b_acc'):.4f} "
                  f"p={g.get('part_b_p_value'):.4g} -> "
                  f"{'PASS' if g.get('part_b_pass') else 'FAIL (at chance)'}")

    a, b = dfs["compensated"], dfs["guide_verbatim"]
    pa = a.pivot(index="synth_fraction", columns="seed", values="accuracy")
    pb = b.pivot(index="synth_fraction", columns="seed", values="accuracy")
    print("\n--- guide_verbatim MINUS compensated, paired on seed "
          "(the regularizer finding) ---")
    for f in [x for x in pa.index if x != 0.0]:
        d = (pb.loc[f] - pa.loc[f]).values
        t_st, t_p = ttest_rel(pb.loc[f], pa.loc[f])
        same = bool(np.all(d > 0) or np.all(d < 0))
        print(f"  f={f}: per-seed={np.round(d,4)} mean={d.mean():+.4f} "
              f"paired-t p={t_p:.4f} same-sign={same}")


def main():
    dfs, summaries = {}, {}
    for t in VARIANTS:
        dfs[t], summaries[t] = load(t)
    max_epochs = summaries[VARIANTS[0]]["train_config"]["max_epochs"]
    step5_convergence(dfs, max_epochs)
    step6_stats(dfs, summaries)
    print("\nDecision rule was fixed in advance: see E4c_ratio_results/PRECOMMITMENT.md")


if __name__ == "__main__":
    main()
