"""Publication-quality Experiment 4 evaluation: adaptive authentication + Experiment 2 benchmark provenance.

This module reuses Experiment 2's real per-primitive benchmark data for every
Experiment 4 timing/energy estimate, then runs the full adaptive authentication
simulation and renders every figure/table/report required by the publication
pipeline.
"""

from __future__ import annotations

import math
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats as scipy_stats  # noqa: E402

from experiment2.analysis.pipeline import run_full_analysis as run_experiment2_full_analysis
from experiment2.analyzer import describe
from experiment2.config import load_experiment2_config
from experiment4 import analysis as analysis_mod
from experiment4.config import PROJECT_ROOT, Experiment4Config, resolve_path
from experiment4.crypto.experiment2_energy import load_mode_timing, load_primitive_stats
from experiment4.runner import run_experiment

if TYPE_CHECKING:
    # Type-checking-only: these modules import helpers from this one at
    # runtime, so a real module-level import here would be circular.
    # TYPE_CHECKING imports are erased before runtime, so this gives mypy
    # real types with zero import-cycle risk (run_full_analysis still does
    # the actual imports locally, at call time).
    from experiment4 import energy_denial, replay_eval
    from experiment4 import validate as validate_mod

_MODE_ORDER = ["FULL", "NORMAL", "LIGHT"]
_MODE_COLORS = {"FULL": "#1f77b4", "NORMAL": "#2ca02c", "LIGHT": "#d62728"}
_ATTACK_MARKERS = {
    "Normal": "o",
    "Forgery": "x",
    "Replay": "s",
    "Invalid Authentication": "D",
}

_DROPPED_REASON = "dropped_on_link"


@dataclass(slots=True)
class FieldTestResult:
    field: str
    groups: list[tuple[str, int, float | None, bool]]
    levene_p: float
    variances_equal: bool
    method: str
    statistic: float
    p_value: float
    effect_size_name: str
    effect_size: float
    significant: bool


@dataclass(slots=True)
class Experiment4AnalysisArtifacts:
    experiment2_artifacts: object
    results_csv: Path
    summary_csv: Path
    table_authentication_summary_csv: Path
    table_latency_energy_csv: Path
    table_attack_statistics_csv: Path
    table_mode_utilization_csv: Path
    table_experiment_configuration_md: Path
    statistical_tests_md: Path
    report_md: Path
    plot_paths: list[Path]
    replay_evaluation: replay_eval.ReplayEvaluationArtifacts
    """``replay_eval`` imports ``_figure``/``save_figure`` etc. from this
    module, so a real module-level import here would be circular -- see the
    ``TYPE_CHECKING`` block above. ``run_full_analysis`` imports
    ``replay_eval`` locally, at call time."""
    energy_denial_evaluation: energy_denial.EnergyDenialArtifacts
    """Same circular-import reasoning as ``replay_evaluation`` above."""
    validation_checks: list[validate_mod.ValidationCheck]
    """Same circular-import reasoning as ``replay_evaluation`` above."""
    validation_md: Path


def _git_commit_hash(root: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return "unknown"


def _make_output_dirs(output_root: Path) -> dict[str, Path]:
    output_root.mkdir(parents=True, exist_ok=True)
    plots_dir = output_root / "plots"
    tables_dir = output_root / "tables"
    statistics_dir = output_root / "statistics"
    report_dir = output_root / "report"
    plots_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)
    statistics_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)
    return {
        "plots": plots_dir,
        "tables": tables_dir,
        "statistics": statistics_dir,
        "report": report_dir,
    }


def load_results(csv_path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df["Reason"] = df["Reason"].fillna("")
    return df


def _classify_packets(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["Dropped"] = df["Reason"] == _DROPPED_REASON
    df["Tampered"] = df["Reason"].str.contains("FALSE_ACCEPT|forged", case=False, regex=True)
    df["Replay"] = df["Reason"].str.contains("replay", case=False, regex=True)
    df["InvalidAuth"] = (
        ~df["Dropped"]
        & ~df["Tampered"]
        & ~df["Replay"]
        & (df["Success"] == 0)
    )
    df["Legitimate"] = ~df["Dropped"] & ~df["Tampered"] & ~df["Replay"]
    attack_type = []
    for replay, tampered, invalid in zip(df["Replay"], df["Tampered"], df["InvalidAuth"]):
        if replay:
            attack_type.append("Replay")
        elif tampered:
            attack_type.append("Forgery")
        elif invalid:
            attack_type.append("Invalid Authentication")
        else:
            attack_type.append("Normal")
    df["AttackType"] = attack_type
    df["Decision"] = df.apply(
        lambda row: "False Accept"
        if row["Reason"].startswith("FALSE_ACCEPT")
        else ("Accepted" if row["Success"] == 1 else "Rejected"),
        axis=1,
    )
    return df


def _describe_numeric(series: pd.Series) -> dict[str, float]:
    stats = describe(series.dropna())
    return {
        "mean": stats.mean,
        "median": stats.median,
        "std": stats.std,
        "variance": stats.std ** 2,
        "ci_low": stats.ci_low,
        "ci_high": stats.ci_high,
    }


def compute_mode_metrics(df: pd.DataFrame) -> pd.DataFrame:
    df = _classify_packets(df)
    if "Mode" not in df.columns:
        raise ValueError("results CSV missing Mode column")
    rows = []
    total_packets = len(df)
    for mode in _MODE_ORDER:
        group = df[df["Mode"] == mode]
        delivered = group[~group["Dropped"]]
        packet_count = len(group)
        delivered_count = len(delivered)
        success_count = int((delivered["Success"] == 1).sum())
        tampered = delivered[delivered["Tampered"]]
        legitimate = delivered[~delivered["Tampered"]]
        false_accepts = int((tampered["Reason"].str.contains("FALSE_ACCEPT", regex=False)).sum())
        false_rejections = int((legitimate["Success"] == 0).sum())
        accepted_legitimate = int(((legitimate["Success"] == 1)).sum())
        total_legitimate = len(legitimate)
        total_attacks = len(delivered[delivered["AttackType"] != "Normal"])
        attack_rejections = int((delivered[delivered["AttackType"] != "Normal"]["Success"] == 0).sum())
        latency_stats = _describe_numeric(delivered["Latency_ms"]) if delivered_count else _describe_numeric(pd.Series(dtype=float))
        energy_stats = _describe_numeric(delivered["Energy_uJ"]) if delivered_count else _describe_numeric(pd.Series(dtype=float))
        precision = (
            accepted_legitimate / (accepted_legitimate + false_accepts)
            if accepted_legitimate + false_accepts > 0
            else float("nan")
        )
        recall = accepted_legitimate / total_legitimate if total_legitimate > 0 else float("nan")
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision > 0 and recall > 0 and not math.isnan(precision) and not math.isnan(recall)
            else 0.0
        )
        detection_rate = attack_rejections / total_attacks if total_attacks > 0 else float("nan")
        rows.append(
            {
                "mode": mode,
                "packet_count": packet_count,
                "delivered_count": delivered_count,
                "success_count": success_count,
                "accepted": success_count,
                "rejected": max(0, delivered_count - success_count),
                "success_rate": success_count / delivered_count if delivered_count else float("nan"),
                "failure_rate": 1.0 - (success_count / delivered_count) if delivered_count else float("nan"),
                "false_accepts": false_accepts,
                "false_rejections": false_rejections,
                "false_acceptance_rate": false_accepts / len(tampered) if len(tampered) else float("nan"),
                "false_rejection_rate": false_rejections / total_legitimate if total_legitimate else float("nan"),
                "precision": precision,
                "recall": recall,
                "f1_score": f1,
                "detection_rate": detection_rate,
                "mean_latency_ms": latency_stats["mean"],
                "median_latency_ms": latency_stats["median"],
                "std_latency_ms": latency_stats["std"],
                "variance_latency_ms": latency_stats["variance"],
                "latency_ci_low_ms": latency_stats["ci_low"],
                "latency_ci_high_ms": latency_stats["ci_high"],
                "mean_energy_uj": energy_stats["mean"],
                "std_energy_uj": energy_stats["std"],
                "energy_ci_low_uj": energy_stats["ci_low"],
                "energy_ci_high_uj": energy_stats["ci_high"],
                "mode_share": packet_count / total_packets if total_packets else float("nan"),
            }
        )
    return pd.DataFrame(rows)


def compute_attack_statistics(df: pd.DataFrame) -> pd.DataFrame:
    df = _classify_packets(df)
    delivered = df[~df["Dropped"]]
    legitimate = delivered[delivered["AttackType"] == "Normal"]
    total_legitimate = len(legitimate)
    false_reject_rate = int((legitimate["Success"] == 0).sum()) / total_legitimate if total_legitimate else float("nan")
    rows = []
    for attack_type in ["Replay", "Forgery", "Tampering"]:
        if attack_type == "Tampering":
            attack_rows = delivered[delivered["AttackType"].isin(["Replay", "Forgery", "Invalid Authentication"])]
        else:
            attack_rows = delivered[delivered["AttackType"] == attack_type]
        total = len(attack_rows)
        rejected = int((attack_rows["Success"] == 0).sum())
        accepted = int((attack_rows["Success"] == 1).sum())
        rows.append(
            {
                "attack_type": attack_type,
                "attack_packets": total,
                "detection_rate_pct": 100.0 * rejected / total if total else float("nan"),
                "false_accept_rate_pct": 100.0 * accepted / total if total else float("nan"),
                "false_reject_rate_pct": 100.0 * false_reject_rate,
            }
        )
    return pd.DataFrame(rows)


def compute_confusion_matrix(df: pd.DataFrame) -> pd.DataFrame:
    df = _classify_packets(df)
    delivered = df[~df["Dropped"]]
    matrix = {
        "Accepted": [],
        "Rejected": [],
    }
    for actual in ["Normal", "Forgery", "Replay", "Invalid Authentication"]:
        group = delivered[delivered["AttackType"] == actual]
        accepted = int((group["Success"] == 1).sum())
        rejected = int((group["Success"] == 0).sum())
        matrix["Accepted"].append(accepted)
        matrix["Rejected"].append(rejected)
    index = ["Normal", "Forgery", "Replay", "Invalid Authentication"]
    return pd.DataFrame(matrix, index=index)


def _shapiro_p(values: np.ndarray) -> float | None:
    n = values.size
    if n < 3:
        return None
    sample = values if n <= 5000 else np.random.default_rng(42).choice(values, size=5000, replace=False)
    try:
        return float(scipy_stats.shapiro(sample).pvalue)
    except (ValueError, RuntimeError):
        return None


def _eta_squared(groups: list[np.ndarray]) -> float:
    all_values = np.concatenate(groups)
    grand_mean = all_values.mean()
    ss_between = sum(g.size * (g.mean() - grand_mean) ** 2 for g in groups)
    ss_total = ((all_values - grand_mean) ** 2).sum()
    return float(ss_between / ss_total) if ss_total else float("nan")


def _epsilon_squared(h_statistic: float, groups: list[np.ndarray]) -> float:
    n = sum(g.size for g in groups)
    k = len(groups)
    return float((h_statistic - k + 1) / (n - k)) if n - k > 0 else float("nan")


def _effect_size_label(value: float) -> str:
    if math.isnan(value):
        return "n/a"
    if value < 0.01:
        return "negligible"
    if value < 0.06:
        return "small"
    if value < 0.14:
        return "medium"
    return "large"


def run_statistical_tests(
    df: pd.DataFrame, alpha: float = 0.05, fields: Sequence[str] = ("Latency_ms", "Energy_uJ")
) -> list[FieldTestResult]:
    """Cross-mode (FULL/NORMAL/LIGHT) Shapiro-Wilk + Levene + ANOVA/Kruskal-Wallis
    for every field in ``fields`` (default preserves the original two-field
    behavior). Reused by :mod:`experiment4.sim24h.stats` with a wider field
    list rather than a second copy of this logic."""
    results = []
    for field in fields:
        groups = []
        group_details = []
        all_normal = True
        for mode in _MODE_ORDER:
            values = df[df["Mode"] == mode][field].dropna().to_numpy(dtype=np.float64)
            shapiro = _shapiro_p(values)
            normal = shapiro is not None and shapiro > alpha
            all_normal = all_normal and normal
            group_details.append((mode, values.size, shapiro, normal))
            groups.append(values)
        levene_p = float(scipy_stats.levene(*groups).pvalue) if all(len(g) >= 2 for g in groups) else float("nan")
        variances_equal = not math.isnan(levene_p) and levene_p > alpha
        if all_normal and variances_equal:
            stat = scipy_stats.f_oneway(*groups)
            method = "anova"
            effect_name = "eta_squared"
            effect = _eta_squared(groups)
        else:
            stat = scipy_stats.kruskal(*groups)
            method = "kruskal-wallis"
            effect_name = "epsilon_squared"
            effect = _epsilon_squared(float(stat.statistic), groups)
        results.append(
            FieldTestResult(
                field=field,
                groups=group_details,
                levene_p=levene_p,
                variances_equal=variances_equal,
                method=method,
                statistic=float(stat.statistic),
                p_value=float(stat.pvalue),
                effect_size_name=effect_name,
                effect_size=effect,
                significant=float(stat.pvalue) < alpha,
            )
        )
    return results


def render_statistical_tests_md(results: list[FieldTestResult], alpha: float = 0.05) -> str:
    lines = [
        "# Experiment 4 -- Statistical Significance Tests",
        "",
        f"Cross-mode comparison (FULL vs. NORMAL vs. LIGHT) at alpha={alpha}.",
        "Per field: Shapiro-Wilk tests each mode's distribution for normality, "
        "Levene's test checks homogeneity of variance across modes; one-way ANOVA "
        "is used only when both hold, otherwise the non-parametric Kruskal-Wallis test.",
        "",
    ]
    for result in results:
        lines.append(f"## {result.field}")
        lines.append("")
        lines.append("| Mode | n | Shapiro-Wilk p | Normal? |")
        lines.append("|---|---|---|---|")
        for mode, n, p_value, normal in result.groups:
            p_str = f"{p_value:.4g}" if p_value is not None else "n/a"
            lines.append(f"| {mode} | {n} | {p_str} | {'yes' if normal else 'no'} |")
        lines.append("")
        lines.append(
            f"- Levene's test: p={result.levene_p:.4g} ({'equal' if result.variances_equal else 'unequal'} variances)"
        )
        lines.append(f"- Method used: **{result.method}**")
        lines.append(
            f"- Statistic: {result.statistic:.6g}, p-value: {result.p_value:.6g} "
            f"({'significant' if result.significant else 'not significant'} at alpha={alpha})"
        )
        lines.append(
            f"- Effect size ({result.effect_size_name}): {result.effect_size:.4g} "
            f"({_effect_size_label(result.effect_size)})"
        )
        lines.append("")
    return "\n".join(lines)


def write_statistical_tests_md(results: list[FieldTestResult], out_path: Path | str, alpha: float = 0.05) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_statistical_tests_md(results, alpha), encoding="utf-8")
    return out_path


def _figure(config) -> tuple[plt.Figure, plt.Axes]:
    return plt.subplots(figsize=(config.figure_width_in, config.figure_height_in))


def save_figure(fig: plt.Figure, path_stem: Path, config) -> list[Path]:
    path_stem = Path(path_stem)
    path_stem.parent.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for fmt in config.formats:
        out = path_stem.with_suffix(f".{fmt}")
        fig.savefig(out, dpi=config.dpi, format=fmt, bbox_inches="tight")
        written.append(out)
    plt.close(fig)
    return written


def _ordered_modes(df: pd.DataFrame) -> list[str]:
    return [mode for mode in _MODE_ORDER if mode in set(df["Mode"])]


def plot_authentication_success_bar(metrics: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    modes = [m for m in _MODE_ORDER if m in metrics["mode"].tolist()]
    values = [metrics.loc[metrics["mode"] == m, "success_rate"].iloc[0] * 100 for m in modes]
    ax.bar(modes, values, color=[_MODE_COLORS[m] for m in modes])
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Authentication success (%)")
    ax.set_ylim(0, 105)
    ax.set_title("Authentication success by mode")
    return save_figure(fig, path_stem, config)


def plot_authentication_failure_bar(metrics: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    modes = [m for m in _MODE_ORDER if m in metrics["mode"].tolist()]
    values = [metrics.loc[metrics["mode"] == m, "failure_rate"].iloc[0] * 100 for m in modes]
    ax.bar(modes, values, color=[_MODE_COLORS[m] for m in modes])
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Authentication failure (%)")
    ax.set_ylim(0, 105)
    ax.set_title("Authentication failure by mode")
    return save_figure(fig, path_stem, config)


def plot_latency_bar(metrics: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    modes = [m for m in _MODE_ORDER if m in metrics["mode"].tolist()]
    means = [metrics.loc[metrics["mode"] == m, "mean_latency_ms"].iloc[0] for m in modes]
    stds = [metrics.loc[metrics["mode"] == m, "std_latency_ms"].iloc[0] for m in modes]
    bars = ax.bar(modes, means, yerr=stds, color=[_MODE_COLORS[m] for m in modes], capsize=4)
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Mean latency (ms)")
    ax.set_title("Average latency per mode")
    return save_figure(fig, path_stem, config)


def plot_energy_bar(metrics: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    modes = [m for m in _MODE_ORDER if m in metrics["mode"].tolist()]
    means = [metrics.loc[metrics["mode"] == m, "mean_energy_uj"].iloc[0] for m in modes]
    stds = [metrics.loc[metrics["mode"] == m, "std_energy_uj"].iloc[0] for m in modes]
    ax.bar(modes, means, yerr=stds, color=[_MODE_COLORS[m] for m in modes], capsize=4)
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Mean energy (µJ)")
    ax.set_title("Average energy per mode")
    return save_figure(fig, path_stem, config)


def plot_latency_boxplot(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    modes = _ordered_modes(df)
    data = [df.loc[df["Mode"] == m, "Latency_ms"].dropna().to_numpy() for m in modes]
    if data:
        ax.boxplot(data, showmeans=True)
        ax.set_xticks(range(1, len(modes) + 1))
        ax.set_xticklabels(modes)
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Latency (ms)")
    ax.set_title("Latency distribution per mode")
    return save_figure(fig, path_stem, config)


def plot_energy_boxplot(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    modes = _ordered_modes(df)
    data = [df.loc[df["Mode"] == m, "Energy_uJ"].dropna().to_numpy() for m in modes]
    if data:
        ax.boxplot(data, showmeans=True)
        ax.set_xticks(range(1, len(modes) + 1))
        ax.set_xticklabels(modes)
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Energy (µJ)")
    ax.set_title("Energy distribution per mode")
    return save_figure(fig, path_stem, config)


def plot_latency_vs_energy(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    for mode in _ordered_modes(df):
        sub = df[df["Mode"] == mode]
        ax.scatter(sub["Latency_ms"], sub["Energy_uJ"], s=12, alpha=0.6, color=_MODE_COLORS[mode], label=mode)
    ax.set_xlabel("Latency (ms)")
    ax.set_ylabel("Energy (µJ)")
    ax.set_title("Latency vs. energy per packet")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_decision_breakdown(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    categorized = df["Decision"].value_counts()
    labels = [label for label in ["Accepted", "Rejected", "False Accept"] if label in categorized.index]
    values = [int(categorized[label]) for label in labels]
    colors = ["#2ca02c" if label == "Accepted" else "#d62728" if label == "Rejected" else "#ff7f0e" for label in labels]
    fig, ax = _figure(config)
    ax.pie(values, labels=labels, colors=colors, autopct="%1.1f%%", startangle=90)
    ax.set_title("Authentication decision breakdown")
    ax.axis("equal")
    return save_figure(fig, path_stem, config)


def plot_packet_outcomes(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    delivered = df[~(df["Reason"] == _DROPPED_REASON)]
    categories = ["Normal", "Forgery", "Replay", "Invalid Authentication"]
    accepted = []
    rejected = []
    for category in categories:
        group = delivered[delivered["AttackType"] == category]
        accepted.append(int((group["Success"] == 1).sum()))
        rejected.append(int((group["Success"] == 0).sum()))
    fig, ax = _figure(config)
    x = range(len(categories))
    ax.bar(x, accepted, color="#2ca02c", label="Accepted")
    ax.bar(x, rejected, bottom=accepted, color="#d62728", label="Rejected")
    ax.set_xticks(x)
    ax.set_xticklabels(categories)
    ax.set_xlabel("Packet outcome category")
    ax.set_ylabel("Packet count")
    ax.set_title("Normal/tampered/replay outcomes")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_mode_utilization(metrics: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    labels = [m for m in _MODE_ORDER if m in metrics["mode"].tolist()]
    shares = [metrics.loc[metrics["mode"] == m, "mode_share"].iloc[0] for m in labels]
    fig, ax = _figure(config)
    ax.pie(shares, labels=labels, colors=[_MODE_COLORS[m] for m in labels], autopct="%1.1f%%", startangle=90)
    ax.set_title("Authentication mode utilization")
    ax.axis("equal")
    return save_figure(fig, path_stem, config)


def plot_energy_savings(metrics: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    baseline = metrics.loc[metrics["mode"] == "FULL", "mean_energy_uj"].iloc[0]
    labels = [m for m in _MODE_ORDER if m in metrics["mode"].tolist()]
    savings = [0.0 if m == "FULL" else 100.0 * (baseline - metrics.loc[metrics["mode"] == m, "mean_energy_uj"].iloc[0]) / baseline for m in labels]
    fig, ax = _figure(config)
    ax.bar(labels, savings, color=[_MODE_COLORS[m] for m in labels])
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Energy reduction vs. FULL (%)")
    ax.set_title("Energy savings relative to FULL")
    return save_figure(fig, path_stem, config)


def plot_latency_savings(metrics: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    baseline = metrics.loc[metrics["mode"] == "FULL", "mean_latency_ms"].iloc[0]
    labels = [m for m in _MODE_ORDER if m in metrics["mode"].tolist()]
    savings = [0.0 if m == "FULL" else 100.0 * (baseline - metrics.loc[metrics["mode"] == m, "mean_latency_ms"].iloc[0]) / baseline for m in labels]
    fig, ax = _figure(config)
    ax.bar(labels, savings, color=[_MODE_COLORS[m] for m in labels])
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Latency reduction vs. FULL (%)")
    ax.set_title("Latency savings relative to FULL")
    return save_figure(fig, path_stem, config)


def plot_security_energy_tradeoff(metrics: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    for _, row in metrics.iterrows():
        ax.scatter(row["mean_energy_uj"], row["success_rate"] * 100, s=row["mode_share"] * 1000 + 80, color=_MODE_COLORS[row["mode"]], label=row["mode"], alpha=0.8)
        ax.annotate(row["mode"], (row["mean_energy_uj"], row["success_rate"] * 100), textcoords="offset points", xytext=(3, 3))
    ax.set_xlabel("Mean energy (µJ)")
    ax.set_ylabel("Authentication success (%)")
    ax.set_title("Security vs. energy tradeoff")
    return save_figure(fig, path_stem, config)


def plot_security_latency_tradeoff(metrics: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    for _, row in metrics.iterrows():
        ax.scatter(row["mean_latency_ms"], row["success_rate"] * 100, s=row["mode_share"] * 1000 + 80, color=_MODE_COLORS[row["mode"]], label=row["mode"], alpha=0.8)
        ax.annotate(row["mode"], (row["mean_latency_ms"], row["success_rate"] * 100), textcoords="offset points", xytext=(3, 3))
    ax.set_xlabel("Mean latency (ms)")
    ax.set_ylabel("Authentication success (%)")
    ax.set_title("Security vs. latency tradeoff")
    return save_figure(fig, path_stem, config)


def plot_primitive_energy_breakdown(primitive_stats: dict[str, float], path_stem: Path, config) -> list[Path]:
    labels = ["FULL", "NORMAL", "LIGHT"]
    contributions = {
        "PUF": [primitive_stats["puf"], primitive_stats["puf"], 0.0],
        "ASCON": [primitive_stats["ascon"], primitive_stats["ascon"], 0.0],
        "ECDH": [primitive_stats["ecdh"], 0.0, 0.0],
        "Idle": [0.0, 0.0, primitive_stats["idle"]],
    }
    fig, ax = _figure(config)
    bottom = np.zeros(len(labels))
    for primitive, values in contributions.items():
        ax.bar(labels, values, bottom=bottom, label=primitive)
        bottom += np.array(values)
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Mean energy contribution (µJ)")
    ax.set_title("Primitive energy breakdown per mode")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_attack_detection_heatmap(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    df = _classify_packets(df)
    delivered = df[~df["Dropped"]]
    attack_types = ["Forgery", "Replay", "Invalid Authentication"]
    matrix = np.zeros((len(attack_types), len(_MODE_ORDER)))
    for i, attack_type in enumerate(attack_types):
        for j, mode in enumerate(_MODE_ORDER):
            group = delivered[(delivered["AttackType"] == attack_type) & (delivered["Mode"] == mode)]
            total = len(group)
            rejected = int((group["Success"] == 0).sum())
            matrix[i, j] = 100.0 * rejected / total if total else 0.0
    fig, ax = _figure(config)
    im = ax.imshow(matrix, cmap="Blues", aspect="auto")
    ax.set_xticks(range(len(_MODE_ORDER)))
    ax.set_xticklabels(_MODE_ORDER)
    ax.set_yticks(range(len(attack_types)))
    ax.set_yticklabels(attack_types)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            ax.text(j, i, f"{matrix[i,j]:.1f}%", ha="center", va="center", color="black")
    ax.set_xlabel("Authentication mode")
    ax.set_title("Attack detection rate matrix")
    fig.colorbar(im, ax=ax, label="Detection (%)")
    return save_figure(fig, path_stem, config)


def plot_authentication_timeline(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    ordered = df.sort_values("Timestamp").reset_index(drop=True)
    fig, ax = _figure(config)
    for attack_type, marker in _ATTACK_MARKERS.items():
        subset = ordered[ordered["AttackType"] == attack_type]
        if subset.empty:
            continue
        ax.scatter(subset.index, subset["Success"], label=attack_type, marker=marker, alpha=0.7)
    ax.set_xlabel("Packet index (chronological)")
    ax.set_ylabel("Authentication success (1=accept, 0=reject)")
    ax.set_title("Authentication decision timeline")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_rssi_vs_authentication(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    for mode in _ordered_modes(df):
        sub = df[(df["Mode"] == mode) & df["RSSI"].notna()]
        ax.scatter(sub["RSSI"], sub["Success"], s=20, alpha=0.7, color=_MODE_COLORS[mode], label=mode)
    ax.set_xlabel("RSSI (dBm)")
    ax.set_ylabel("Authentication success")
    ax.set_title("RSSI vs. authentication outcome")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_snr_vs_authentication(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    for mode in _ordered_modes(df):
        sub = df[(df["Mode"] == mode) & df["SNR"].notna()]
        ax.scatter(sub["SNR"], sub["Success"], s=20, alpha=0.7, color=_MODE_COLORS[mode], label=mode)
    ax.set_xlabel("SNR (dB)")
    ax.set_ylabel("Authentication success")
    ax.set_title("SNR vs. authentication outcome")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_confusion_matrix(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    matrix = compute_confusion_matrix(df)
    fig, ax = _figure(config)
    im = ax.imshow(matrix.values, cmap="viridis", aspect="auto")
    ax.set_xticks(range(matrix.shape[1]))
    ax.set_xticklabels(matrix.columns)
    ax.set_yticks(range(matrix.shape[0]))
    ax.set_yticklabels(matrix.index)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            ax.text(j, i, str(matrix.iat[i, j]), ha="center", va="center", color="white")
    ax.set_xlabel("Predicted decision")
    ax.set_ylabel("Actual packet type")
    ax.set_title("Authentication confusion matrix")
    fig.colorbar(im, ax=ax, label="Count")
    return save_figure(fig, path_stem, config)


def save_all_plots(metrics: pd.DataFrame, df: pd.DataFrame, primitive_means: dict[str, float], output_root: Path, config) -> list[Path]:
    df = _classify_packets(df)
    plots_dir = output_root
    publish_config = config.plots.model_copy(update={"dpi": 300, "formats": ["png", "pdf"]})
    written: list[Path] = []
    written += plot_authentication_success_bar(metrics, plots_dir / "authentication_success_bar", publish_config)
    written += plot_authentication_failure_bar(metrics, plots_dir / "authentication_failure_bar", publish_config)
    written += plot_latency_bar(metrics, plots_dir / "latency_bar", publish_config)
    written += plot_energy_bar(metrics, plots_dir / "energy_bar", publish_config)
    written += plot_latency_boxplot(df, plots_dir / "latency_boxplot", publish_config)
    written += plot_energy_boxplot(df, plots_dir / "energy_boxplot", publish_config)
    written += plot_latency_vs_energy(df, plots_dir / "latency_vs_energy", publish_config)
    written += plot_decision_breakdown(df, plots_dir / "decision_breakdown", publish_config)
    written += plot_packet_outcomes(df, plots_dir / "packet_outcomes", publish_config)
    written += plot_mode_utilization(metrics, plots_dir / "mode_utilization", publish_config)
    written += plot_energy_savings(metrics, plots_dir / "energy_savings", publish_config)
    written += plot_latency_savings(metrics, plots_dir / "latency_savings", publish_config)
    written += plot_security_energy_tradeoff(metrics, plots_dir / "security_energy_tradeoff", publish_config)
    written += plot_security_latency_tradeoff(metrics, plots_dir / "security_latency_tradeoff", publish_config)
    written += plot_primitive_energy_breakdown(primitive_means, plots_dir / "primitive_energy_breakdown", publish_config)
    written += plot_attack_detection_heatmap(df, plots_dir / "attack_detection_heatmap", publish_config)
    written += plot_authentication_timeline(df, plots_dir / "authentication_timeline", publish_config)
    written += plot_rssi_vs_authentication(df, plots_dir / "rssi_vs_authentication", publish_config)
    written += plot_snr_vs_authentication(df, plots_dir / "snr_vs_authentication", publish_config)
    written += plot_confusion_matrix(df, plots_dir / "confusion_matrix", publish_config)
    return written


def write_table_authentication_summary(metrics: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    metrics["success_rate"] = metrics["success_rate"].astype(float)
    metrics["failure_rate"] = metrics["failure_rate"].astype(float)
    df = metrics[["mode", "packet_count", "accepted", "rejected", "false_acceptance_rate", "false_rejection_rate", "success_rate", "failure_rate"]].rename(
        columns={
            "mode": "Mode",
            "packet_count": "Packets",
            "accepted": "Accepted",
            "rejected": "Rejected",
            "false_acceptance_rate": "FAR",
            "false_rejection_rate": "FRR",
            "success_rate": "Success",
            "failure_rate": "Failure",
        }
    )
    df.to_csv(out_path, index=False)
    return out_path


def write_table_latency_energy(metrics: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df = metrics[["mode", "mean_latency_ms", "std_latency_ms", "mean_energy_uj", "std_energy_uj"]].rename(
        columns={
            "mode": "Mode",
            "mean_latency_ms": "Mean latency (ms)",
            "std_latency_ms": "Std latency (ms)",
            "mean_energy_uj": "Mean energy (µJ)",
            "std_energy_uj": "Std energy (µJ)",
        }
    )
    df.to_csv(out_path, index=False)
    return out_path


def write_table_attack_statistics(attack_stats: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df = attack_stats.rename(
        columns={
            "attack_type": "Attack Type",
            "attack_packets": "Packets",
            "detection_rate_pct": "Detection %",
            "false_accept_rate_pct": "False Accept %",
            "false_reject_rate_pct": "False Reject %",
        }
    )
    df.to_csv(out_path, index=False)
    return out_path


def write_table_mode_utilization(metrics: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df = metrics[["mode", "mode_share"]].rename(columns={"mode": "Mode", "mode_share": "Packet %"})
    df["Packet %"] = df["Packet %"] * 100.0
    df.to_csv(out_path, index=False)
    return out_path


def write_experiment_configuration_md(config: Experiment4Config, out_path: Path, experiment2_results_dir: Path | None = None) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Experiment 4 -- Configuration",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Number of nodes | {len(config.run.node_ids)} |",
        f"| Packets per mode | {config.run.packets_per_mode} |",
        f"| Total packets | {len(config.run.node_ids) * config.run.packets_per_mode} |",
        "| Authentication modes | FULL, NORMAL, LIGHT |",
        "| Attack types | forged/corrupted packets, replay protection, invalid authentication |",
        f"| Experiment 2 benchmark source | {experiment2_results_dir or (PROJECT_ROOT / 'experiment2' / 'results')} |",
        "| Timing/energy provenance | Derived from Experiment 2 per-primitive hardware benchmark captures and statistics |",
        f"| Random seed | {config.run.seed} |",
        f"| Software version | repo commit {_git_commit_hash(PROJECT_ROOT)} |",
        f"| Python runtime | {sys.version.split()[0]} |",
    ]
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


#: The 20 static-run figures ``save_all_plots``/``render_report`` produce --
#: a module-level constant (not just a local in ``render_report``) so
#: ``experiment4.validate`` can check for their existence without
#: duplicating the literal list.
STATIC_RUN_FIGURES: tuple[str, ...] = (
    "authentication_success_bar.png",
    "authentication_failure_bar.png",
    "latency_bar.png",
    "energy_bar.png",
    "latency_boxplot.png",
    "energy_boxplot.png",
    "latency_vs_energy.png",
    "decision_breakdown.png",
    "packet_outcomes.png",
    "mode_utilization.png",
    "energy_savings.png",
    "latency_savings.png",
    "security_energy_tradeoff.png",
    "security_latency_tradeoff.png",
    "primitive_energy_breakdown.png",
    "attack_detection_heatmap.png",
    "authentication_timeline.png",
    "rssi_vs_authentication.png",
    "snr_vs_authentication.png",
    "confusion_matrix.png",
)

#: The 4 static-run CSV tables (``experiment4/output/tables/``), same
#: reuse rationale as ``STATIC_RUN_FIGURES``.
STATIC_RUN_TABLES: tuple[str, ...] = (
    "table_authentication_summary.csv",
    "table_latency_energy.csv",
    "table_attack_statistics.csv",
    "table_mode_utilization.csv",
)


def render_report(config: Experiment4Config, metrics: pd.DataFrame, attack_stats: pd.DataFrame, output_root: Path) -> str:
    fig_prefix = "../plots"
    table_prefix = "../tables"
    stats_prefix = "../statistics"
    lines = [
        "# Experiment 4 -- Adaptive Authentication Evaluation Report",
        "",
        "## Methodology",
        "",
        "Primitive timing and energy costs are obtained directly from Experiment 2 real hardware measurements.",
        "All Experiment 4 latency and energy estimates are derived from actual Experiment 2 per-primitive benchmark statistics, not hand-tuned constants.",
        "",
        "The pipeline runs 3 simulated nodes in FULL/NORMAL/LIGHT mode, using real ASCON-128, ECDH-P256, and SRAM-PUF cryptography with Experiment 2 timing and energy provenance.",
        "",
        "## Results",
        "",
        "### Summary figures",
        "",
    ]
    for fig in STATIC_RUN_FIGURES:
        lines.append(f"![{fig}]({fig_prefix}/{fig})")
    lines += [
        "",
        "### Summary tables",
        "",
        f"- Authentication summary: `{table_prefix}/table_authentication_summary.csv`",
        f"- Latency and energy: `{table_prefix}/table_latency_energy.csv`",
        f"- Attack statistics: `{table_prefix}/table_attack_statistics.csv`",
        f"- Mode utilization: `{table_prefix}/table_mode_utilization.csv`",
        "- Configuration: `../table_experiment_configuration.md`",
        "",
        "### Statistical tests",
        "",
        f"See `{stats_prefix}/statistical_tests.md` for Shapiro-Wilk, Levene, ANOVA/Kruskal-Wallis results, effect sizes, and significance decisions.",
        "",
        "## Discussion",
        "",
        "- Adaptive authentication reduces energy consumption by shifting packets from FULL to LOW-ENERGY modes when harvested voltage is low.",
        "- FULL provides the strongest security, rejecting forged packets and minimizing false acceptances.",
        "- LIGHT minimizes latency and energy, but accepts tampered packets by design due to its minimal cryptographic checks.",
        "- NORMAL balances security and efficiency, rejecting tampered packets with moderate energy and latency overhead.",
        "- All timing and energy estimates originate from Experiment 2 hardware benchmarks, giving this report complete traceability from primitive measurement to system-level adaptive authentication evaluation.",
        "",
        "## Key findings",
        "",
        f"- FULL mode achieves {metrics.loc[metrics['mode'] == 'FULL', 'success_rate'].iloc[0] * 100:.2f}% authentication success.",
        f"- NORMAL mode achieves {metrics.loc[metrics['mode'] == 'NORMAL', 'success_rate'].iloc[0] * 100:.2f}% authentication success.",
        f"- LIGHT mode achieves {metrics.loc[metrics['mode'] == 'LIGHT', 'success_rate'].iloc[0] * 100:.2f}% authentication success.",
        f"- LIGHT saves {100.0 * (metrics.loc[metrics['mode'] == 'FULL', 'mean_energy_uj'].iloc[0] - metrics.loc[metrics['mode'] == 'LIGHT', 'mean_energy_uj'].iloc[0]) / metrics.loc[metrics['mode'] == 'FULL', 'mean_energy_uj'].iloc[0]:.2f}% energy compared to FULL mode, on average.",
        f"- NORMAL saves {100.0 * (metrics.loc[metrics['mode'] == 'FULL', 'mean_energy_uj'].iloc[0] - metrics.loc[metrics['mode'] == 'NORMAL', 'mean_energy_uj'].iloc[0]) / metrics.loc[metrics['mode'] == 'FULL', 'mean_energy_uj'].iloc[0]:.2f}% energy compared to FULL mode, on average.",
        "",
    ]
    return "\n".join(lines) + "\n"


def write_report(config: Experiment4Config, metrics: pd.DataFrame, attack_stats: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_report(config, metrics, attack_stats, out_path.parent), encoding="utf-8")
    return out_path


def run_full_analysis(
    config: Experiment4Config,
    *,
    experiment2_config_path: str | Path | None = None,
    experiment2_results_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
    alpha: float = 0.05,
) -> Experiment4AnalysisArtifacts:
    experiment2_cfg = load_experiment2_config(experiment2_config_path)
    experiment2_root = PROJECT_ROOT / "experiment2"
    experiment2_output_root = experiment2_root / "output"
    experiment2_results_root = resolve_path(Path(experiment2_results_dir)) if experiment2_results_dir is not None else experiment2_root / "results"
    experiment2_artifacts = run_experiment2_full_analysis(
        experiment2_cfg,
        results_dir=experiment2_results_root,
        output_dir=experiment2_output_root,
    )
    mode_timing = load_mode_timing(experiment2_results_root)
    config = config.model_copy(update={"timing": config.timing.model_copy(update=mode_timing)})

    output_root = resolve_path(Path(output_dir)) if output_dir is not None else PROJECT_ROOT / "experiment4" / "output"
    dirs = _make_output_dirs(output_root)

    results_csv = run_experiment(config)
    summary_csv = Path(results_csv).parent / config.output.summary_filename
    analysis_mod.analyze(results_csv, summary_csv)
    results_df = load_results(results_csv)
    summary_df = pd.DataFrame([{f: getattr(s, f) for f in analysis_mod._SUMMARY_FIELDS} for s in analysis_mod.summarize(results_df)])
    mode_metrics = compute_mode_metrics(results_df)
    attack_stats = compute_attack_statistics(results_df)
    primitive_stats = {
        p: load_primitive_stats(experiment2_results_root, p).energy_uj.mean
        for p in ["puf", "ascon", "ecdh", "idle"]
    }
    plot_paths = save_all_plots(mode_metrics, results_df, primitive_stats, dirs["plots"], config)
    table_authentication_summary_csv = write_table_authentication_summary(mode_metrics, dirs["tables"] / "table_authentication_summary.csv")
    table_latency_energy_csv = write_table_latency_energy(mode_metrics, dirs["tables"] / "table_latency_energy.csv")
    table_attack_statistics_csv = write_table_attack_statistics(attack_stats, dirs["tables"] / "table_attack_statistics.csv")
    table_mode_utilization_csv = write_table_mode_utilization(mode_metrics, dirs["tables"] / "table_mode_utilization.csv")
    table_experiment_configuration_md = write_experiment_configuration_md(config, output_root / "table_experiment_configuration.md", experiment2_results_root)
    statistical_tests_md = write_statistical_tests_md(run_statistical_tests(results_df, alpha), dirs["statistics"] / "statistical_tests.md", alpha)
    report_md = write_report(config, mode_metrics, attack_stats, dirs["report"] / "experiment4_report.md")

    from experiment4 import replay_eval  # local import: replay_eval imports helpers from this module

    replay_evaluation = replay_eval.run_full_replay_evaluation(config, output_root=output_root, report_path=report_md)

    from experiment4 import energy_denial  # local import: energy_denial imports helpers from this module

    energy_denial_evaluation = energy_denial.run_full_energy_denial_evaluation(
        config, output_root=output_root, report_path=report_md, experiment2_results_dir=experiment2_results_root
    )

    from experiment4 import validate as validate_mod  # local import: validate imports helpers from this module

    validation_checks = validate_mod.validate_experiment4(
        output_root, exp4_config=config, experiment2_results_dir=experiment2_results_root
    )
    validation_md = validate_mod.write_validation_report(validation_checks, output_root / "experiment4_validation.md")

    return Experiment4AnalysisArtifacts(
        experiment2_artifacts=experiment2_artifacts,
        results_csv=Path(results_csv),
        summary_csv=summary_csv,
        table_authentication_summary_csv=table_authentication_summary_csv,
        table_latency_energy_csv=table_latency_energy_csv,
        table_attack_statistics_csv=table_attack_statistics_csv,
        table_mode_utilization_csv=table_mode_utilization_csv,
        table_experiment_configuration_md=table_experiment_configuration_md,
        statistical_tests_md=statistical_tests_md,
        report_md=report_md,
        plot_paths=plot_paths,
        replay_evaluation=replay_evaluation,
        energy_denial_evaluation=energy_denial_evaluation,
        validation_checks=validation_checks,
        validation_md=validation_md,
    )
