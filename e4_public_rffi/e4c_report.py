"""Reporting for the E4c synthetic/real ratio ablation.

Reads the per-run CSVs and summary JSONs written by e4_ratio_ablation.py and
produces the plots plus a markdown report. Computes nothing new about the
models -- purely a rendering of what the ablation measured.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_OUT_DIR = _HERE / "E4c_ratio_results"
_PLOTS_DIR = _OUT_DIR / "plots"
CHANCE = 1.0 / 30
VARIANTS = [("compensated", "Receiver-chain matched (fixed)", "#1f77b4", "o"),
            ("guide_verbatim", "Guide verbatim (raw CFO on IQ)", "#d62728", "s")]


def _load(tag):
    f = _OUT_DIR / f"ratio_ablation_results_{tag}.csv"
    s = _OUT_DIR / f"E4c_summary_{tag}.json"
    if not f.exists():
        return None, None
    return pd.read_csv(f), json.loads(s.read_text())


def plot_metric(metric, ylabel, fname, summaries):
    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    for tag, label, color, marker in VARIANTS:
        df, _ = _load(tag)
        if df is None:
            continue
        g = df.groupby("synth_fraction")[metric].agg(["mean", "std"]).reset_index()
        ax.errorbar(g["synth_fraction"], g["mean"], yerr=g["std"], marker=marker,
                    capsize=4, lw=1.8, color=color, label=label)
    ref = next((s for s in summaries.values() if s), None)
    if metric == "accuracy":
        ax.axhline(CHANCE, ls=":", c="gray", lw=1.4,
                   label=f"chance (1/30 = {CHANCE:.3f})")
        if ref and ref.get("cfo_baseline_reference"):
            v = ref["cfo_baseline_reference"]["accuracy"]
            ax.axhline(v, ls="--", c="green", lw=1.4,
                       label=f"CFO RandomForest baseline ({v:.3f})")
    elif metric == "auroc_macro":
        ax.axhline(0.5, ls=":", c="gray", lw=1.4, label="chance (0.5)")
        if ref and ref.get("cfo_baseline_reference"):
            v = ref["cfo_baseline_reference"]["auroc_macro"]
            ax.axhline(v, ls="--", c="green", lw=1.4,
                       label=f"CFO baseline ({v:.3f})")
    ax.set_xlabel("synthetic fraction of the training pool  (total held constant "
                  f"at {ref['n_train_constant'] if ref else 15000} packets)")
    ax.set_ylabel(ylabel)
    ax.set_title(f"{ylabel} on the REAL held-out test set vs. synthetic training ratio")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    p = _PLOTS_DIR / fname
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


def main():
    _PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    summaries = {}
    for tag, *_ in VARIANTS:
        _, s = _load(tag)
        summaries[tag] = s
    made = [
        plot_metric("accuracy", "Accuracy", "accuracy_vs_ratio.png", summaries),
        plot_metric("auroc_macro", "Macro AUROC", "auroc_vs_ratio.png", summaries),
        plot_metric("ece", "Expected calibration error", "ece_vs_ratio.png", summaries),
    ]
    for p in made:
        print("wrote", p)

    lines = ["# E4c -- synthetic/real ratio training ablation", ""]
    lines += [
        "All accuracies and AUROCs below are measured on the **real**, held-out",
        "`dataset_seen_devices.h5` (12,000 packets, 30 devices). Synthetic data is",
        "training-only. The training pool size is held constant across every mix, so",
        "only the ratio varies, never the sample count.", "",
    ]
    for tag, label, _, _ in VARIANTS:
        df, s = _load(tag)
        if df is None:
            continue
        lines += [f"## {label} (`{tag}`)", ""]
        g = df.groupby("synth_fraction").agg(
            acc_mean=("accuracy", "mean"), acc_std=("accuracy", "std"),
            auroc_mean=("auroc_macro", "mean"), auroc_std=("auroc_macro", "std"),
            ece_mean=("ece", "mean"), diverged=("diverged", "sum"),
            epochs=("epochs_run", "mean"),
        ).reset_index()
        lines += ["| synth frac | accuracy | macro AUROC | ECE | diverged runs | mean epochs |",
                  "|---|---|---|---|---|---|"]
        for _, r in g.iterrows():
            lines.append(
                f"| {r['synth_fraction']:.1f} | {r['acc_mean']:.4f} ± {r['acc_std']:.4f} "
                f"| {r['auroc_mean']:.4f} ± {r['auroc_std']:.4f} | {r['ece_mean']:.4f} "
                f"| {int(r['diverged'])}/3 | {r['epochs']:.0f} |")
        gate = s.get("realism_gate") or {}
        if gate:
            lines += ["", "**Realism gate:** "
                      f"Part A {'PASS' if gate.get('part_a_pass') else 'FAIL'}; "
                      f"Part C span {gate.get('synth_recoverable_cfo_span_hz', float('nan')):.1f} Hz "
                      f"({'PASS' if gate.get('part_c_pass') else 'FAIL'}); "
                      f"Part B acc {gate.get('part_b_acc', float('nan')):.4f} "
                      f"vs chance {CHANCE:.4f}, binomial p={gate.get('part_b_p_value', float('nan')):.3g} "
                      f"({'PASS' if gate.get('part_b_pass') else 'FAIL'})."]
        cfo = s.get("cfo_baseline_reference") or {}
        if cfo:
            lines += ["", f"**CFO RandomForest reference:** accuracy {cfo['accuracy']:.4f}, "
                      f"macro AUROC {cfo['auroc_macro']:.4f}."]
        lines += ["", f"Divergent runs across the whole sweep: "
                  f"**{s.get('n_diverged_total')}/{len(df)}**.", ""]
    lines += ["## Plots", ""]
    lines += [f"![{p.stem}](plots/{p.name})" for p in made]
    out = _OUT_DIR / "E4c_Ratio_Ablation_Report.md"
    out.write_text("\n".join(lines) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
