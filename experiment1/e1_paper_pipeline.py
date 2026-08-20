"""Experiment 1 -- paper-ready SRAM-PUF characterization report.

Standalone, first-capture-as-reference BER/HD analysis requested for the E1
write-up (boot_summary.csv / intra_device_BER.csv / inter_device_HD.csv /
statistics.txt / plots / E1_SRAM_PUF_Report.md under ``experiment1/E1_results/``).

This is a *different* methodology from the majority-vote + ECC pipeline in
``experiment1.analysis`` (see ``run_exp1_real.py`` -> ``results_exp1/``):
here the reference is simply the first cold-boot capture of each device,
not a per-bit majority vote across all captures. It reuses the same tested
building blocks -- ``boot_log_ingest.parse_boot_log`` for parsing/validation
and ``experiment1.metrics`` for BER/HD/statistics -- rather than
reimplementing hex parsing or Hamming-distance math.

    .venv/bin/python -m experiment1.e1_paper_pipeline
"""

from __future__ import annotations

import itertools
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from experiment1.boot_log_ingest import BootLogParseError, parse_boot_log
from experiment1.metrics import bit_error_rate, describe, normalized_hamming_distance

_HERE = Path(__file__).resolve().parent
_BOOT_LOGS = {
    "NODE01": _HERE / "node1_boot.csv",
    "NODE02": _HERE / "node2_boot.csv",
    "NODE03": _HERE / "node3_boot.csv",
}
_MIN_RECOMMENDED_BOOTS = 50
_HIGH_BER_THRESHOLD = 0.15
_RESULTS_DIR = _HERE / "E1_results"
_PLOTS_DIR = _RESULTS_DIR / "plots"


def load_boards() -> dict[str, list]:
    boards = {}
    for board, path in _BOOT_LOGS.items():
        try:
            boards[board] = parse_boot_log(path, board)
        except BootLogParseError as exc:
            raise SystemExit(f"failed to parse {path}: {exc}") from exc
    return boards


def step1_boot_summary(boards: dict[str, list]) -> pd.DataFrame:
    rows = []
    print(f"{'Node':<8}| {'Device ID':<14}| {'Boots':<6}| {'SRAM bits':<10}| {'Bad CRC':<8}| {'Insufficient?'}")
    print("-" * 70)
    for board, captures in boards.items():
        device_ids = {c.metadata.device_id for c in captures}
        bit_lengths = {c.metadata.bit_length for c in captures}
        bad_crc = sum(not c.metadata.crc32_ok for c in captures)
        n = len(captures)
        insufficient = n < _MIN_RECOMMENDED_BOOTS
        if len(device_ids) > 1:
            print(f"WARNING: {board} has inconsistent DEVICE_ID values: {device_ids}")
        if len(bit_lengths) > 1:
            print(f"WARNING: {board} has inconsistent BIT_LENGTH values: {bit_lengths}")
        device_id = next(iter(device_ids)) if len(device_ids) == 1 else "/".join(sorted(device_ids))
        bit_length = next(iter(bit_lengths)) if len(bit_lengths) == 1 else "/".join(str(b) for b in sorted(bit_lengths))
        print(
            f"{board:<8}| {device_id:<14}| {n:<6}| {bit_length!s:<10}| {bad_crc:<8}| "
            f"{'YES' if insufficient else 'no'}"
        )
        if insufficient:
            print(f'  -> "Insufficient captures for recommended E1 validation" ({board}: {n} < {_MIN_RECOMMENDED_BOOTS})')
        rows.append(
            {
                "node": board,
                "device_id": device_id,
                "num_boots": n,
                "sram_bits": bit_length,
                "duplicate_device_ids": len(device_ids) > 1,
                "inconsistent_bit_length": len(bit_lengths) > 1,
                "bad_crc_count": bad_crc,
                "insufficient_captures": insufficient,
            }
        )
    boot_counts = {r["num_boots"] for r in rows}
    if len(boot_counts) > 1:
        print(f"\nNOTE: boot counts differ across nodes: { {r['node']: r['num_boots'] for r in rows} }")
    return pd.DataFrame(rows)


def step5_intra_device_ber(boards: dict[str, list]) -> pd.DataFrame:
    rows = []
    for board, captures in boards.items():
        reference = captures[0].bits
        for c in captures:
            ber = bit_error_rate(reference, c.bits)
            rows.append({"node": board, "capture_index": c.metadata.capture_index, "ber": ber})
    df = pd.DataFrame(rows)
    for board in boards:
        board_df = df[df["node"] == board]
        high = board_df[board_df["ber"] > _HIGH_BER_THRESHOLD]
        if not high.empty:
            print(
                f"WARNING: {board} has {len(high)} capture(s) with BER > {_HIGH_BER_THRESHOLD:.0%} "
                f"(max {high['ber'].max():.4f}) -- investigate before reporting"
            )
    return df


def step6_inter_device_hd(boards: dict[str, list]) -> pd.DataFrame:
    references = {board: captures[0].bits for board, captures in boards.items()}
    rows = []
    for a, b in itertools.combinations(references, 2):
        hd = normalized_hamming_distance(references[a], references[b])
        rows.append({"pair": f"{a}-{b}", "hamming_distance": hd})
    return pd.DataFrame(rows)


def step7_statistics(ber_df: pd.DataFrame, hd_df: pd.DataFrame) -> tuple[dict, str]:
    per_board_stats = {}
    lines = ["E1 SRAM-PUF Statistical Summary", "=" * 40, ""]
    for board in ber_df["node"].unique():
        # exclude the reference capture itself (BER against itself is always 0)
        vals = ber_df[(ber_df["node"] == board) & (ber_df["capture_index"] != 0)]["ber"].to_numpy()
        stats = describe(vals)
        per_board_stats[board] = stats
        reliability = (1 - stats.mean) * 100
        lines.append(f"{board}:")
        lines.append(f"  Mean BER:       {stats.mean:.4%}")
        lines.append(f"  Median BER:     {stats.median:.4%}")
        lines.append(f"  Std BER:        {stats.std:.4%}")
        lines.append(f"  Min BER:        {stats.minimum:.4%}")
        lines.append(f"  Max BER:        {stats.maximum:.4%}")
        lines.append(f"  95% CI:         [{stats.ci_low:.4%}, {stats.ci_high:.4%}]")
        lines.append(f"  Reliability:    {reliability:.4f}%")
        lines.append("")

    all_ber = ber_df[ber_df["capture_index"] != 0]["ber"].to_numpy()
    overall_ber = describe(all_ber)
    overall_reliability = (1 - overall_ber.mean) * 100
    hd_stats = describe(hd_df["hamming_distance"].to_numpy())

    lines.append("Inter-device Hamming distance:")
    lines.append(f"  Mean HD:  {hd_stats.mean:.4%}")
    lines.append(f"  Std HD:   {hd_stats.std:.4%}")
    lines.append("")
    lines.append("Overall:")
    lines.append(f"  Average Intra BER:    {overall_ber.mean:.4%}")
    lines.append(f"  Average Reliability:  {overall_reliability:.4f}%")
    lines.append(f"  Average Inter HD:     {hd_stats.mean:.4%}")

    summary = {
        "per_board": per_board_stats,
        "overall_ber": overall_ber,
        "overall_reliability": overall_reliability,
        "hd_stats": hd_stats,
    }
    return summary, "\n".join(lines)


def step9_plots(ber_df: pd.DataFrame, hd_df: pd.DataFrame, summary: dict) -> None:
    _PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    boards = list(summary["per_board"])

    # Figure 1: intra-device BER distribution (boxplot), excluding self-comparison
    fig, ax = plt.subplots(figsize=(6, 4))
    data = [ber_df[(ber_df["node"] == b) & (ber_df["capture_index"] != 0)]["ber"] * 100 for b in boards]
    ax.boxplot(data, tick_labels=boards)
    ax.set_xlabel("Device")
    ax.set_ylabel("BER (%)")
    ax.set_title("Intra-device BER distribution")
    fig.tight_layout()
    fig.savefig(_PLOTS_DIR / "ber_distribution.png", dpi=150)
    plt.close(fig)

    # Figure 2: reliability
    fig, ax = plt.subplots(figsize=(6, 4))
    reliabilities = [(1 - summary["per_board"][b].mean) * 100 for b in boards]
    ax.bar(boards, reliabilities, color="#4C72B0")
    ax.set_xlabel("Device")
    ax.set_ylabel("Reliability (%)")
    ax.set_title("PUF Reliability")
    ax.set_ylim(min(90, min(reliabilities) - 2), 100.5)
    fig.tight_layout()
    fig.savefig(_PLOTS_DIR / "reliability.png", dpi=150)
    plt.close(fig)

    # Figure 3: inter-device uniqueness
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(hd_df["pair"], hd_df["hamming_distance"] * 100, color="#DD8452")
    ax.axhline(50, color="gray", linestyle="--", linewidth=1, label="ideal (50%)")
    ax.set_xlabel("Device pair")
    ax.set_ylabel("Hamming distance (%)")
    ax.set_title("Inter-device uniqueness")
    ax.legend()
    fig.tight_layout()
    fig.savefig(_PLOTS_DIR / "hamming_distance.png", dpi=150)
    plt.close(fig)

    # Figure 4: BER over boot index, per device
    fig, ax = plt.subplots(figsize=(7, 4))
    for b in boards:
        board_df = ber_df[ber_df["node"] == b]
        ax.plot(board_df["capture_index"], board_df["ber"] * 100, marker="o", markersize=3, label=b)
    ax.set_xlabel("Boot index")
    ax.set_ylabel("BER (%)")
    ax.set_title("BER over boot index")
    ax.legend()
    fig.tight_layout()
    fig.savefig(_PLOTS_DIR / "ber_over_boot_index.png", dpi=150)
    plt.close(fig)


def step10_report(boot_df: pd.DataFrame, hd_df: pd.DataFrame, summary: dict) -> str:
    boards = list(summary["per_board"])
    boot_counts = {row["node"]: row["num_boots"] for _, row in boot_df.iterrows()}
    boot_counts_differ = len(set(boot_counts.values())) > 1
    insufficient = [b for b in boards if boot_df.set_index("node").loc[b, "insufficient_captures"]]

    lines = [
        "# E1 SRAM-PUF Report",
        "",
        "## 1. Experimental setup",
        "",
        f"Three Heltec ESP32 devices ({', '.join(boards)}) were evaluated under cold "
        "power-cycle conditions. Each boot generated a 4096-bit SRAM response, captured "
        "over USB serial and validated against a firmware-computed CRC32 before analysis. "
        "Intra-device bit error rate (BER) was measured against each device's first "
        "cold-boot capture as the reference; inter-device Hamming distance (HD) was "
        "measured between the first captures of each device pair.",
        "",
        "## 2. Number of captures",
        "",
    ]
    for b in boards:
        lines.append(f"- {b}: {boot_counts[b]} boots")
    if boot_counts_differ:
        lines.append("")
        lines.append(f"**Note:** boot counts differ between nodes ({boot_counts}).")
    if insufficient:
        lines.append("")
        lines.append(
            f"**Note:** {', '.join(insufficient)} had fewer than {_MIN_RECOMMENDED_BOOTS} captures "
            "-- insufficient captures for recommended E1 validation. Analysis below proceeds "
            "with the available captures."
        )

    lines += [
        "",
        "## 3. Reliability result",
        "",
        f"Average intra-device BER was {summary['overall_ber'].mean:.2%} "
        f"(std {summary['overall_ber'].std:.2%}), giving an average reliability of "
        f"{summary['overall_reliability']:.2f}%.",
        "",
        "| Device | Mean BER | Std BER | Reliability |",
        "|---|---|---|---|",
    ]
    for b in boards:
        s = summary["per_board"][b]
        lines.append(f"| {b} | {s.mean:.2%} | {s.std:.4f} | {(1 - s.mean) * 100:.2f}% |")

    high_ber_boards = [b for b in boards if summary["per_board"][b].mean > _HIGH_BER_THRESHOLD]
    if high_ber_boards:
        lines.append("")
        lines.append(
            f"**Investigate:** {', '.join(high_ber_boards)} show mean BER above the "
            f"{_HIGH_BER_THRESHOLD:.0%} threshold."
        )

    lines += [
        "",
        "## 4. Uniqueness result",
        "",
        f"The average inter-device Hamming distance was {summary['hd_stats'].mean:.2%} "
        f"(std {summary['hd_stats'].std:.2%}), indicating "
        f"{'strong' if 0.4 <= summary['hd_stats'].mean <= 0.6 else 'atypical'} device uniqueness "
        "relative to the ideal 50% for independent PUF instances.",
        "",
        "| Pair | Hamming Distance |",
        "|---|---|",
    ]
    for _, row in hd_df.iterrows():
        lines.append(f"| {row['pair']} | {row['hamming_distance']:.2%} |")

    reliability_ok = summary["overall_reliability"] >= 90
    uniqueness_ok = 0.4 <= summary["hd_stats"].mean <= 0.6
    conclusion = (
        "The measured SRAM-PUF characteristics satisfy the reliability and uniqueness "
        "requirements for EH-CLAP hardware authentication."
        if reliability_ok and uniqueness_ok
        else "The measured SRAM-PUF characteristics do not fully satisfy the reliability "
        "and/or uniqueness requirements for EH-CLAP hardware authentication as measured; "
        "further investigation is recommended before relying on these devices."
    )
    lines += ["", "## 5. Final conclusion", "", conclusion, ""]
    return "\n".join(lines)


def main() -> None:
    _RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 50)
    print("STEP 1 -- LOAD AND INSPECT FILES")
    print("=" * 50)
    boards = load_boards()
    boot_df = step1_boot_summary(boards)
    boot_df.to_csv(_RESULTS_DIR / "boot_summary.csv", index=False)

    print()
    print("=" * 50)
    print("STEPS 2-4 -- EXTRACT / VALIDATE / CONVERT")
    print("=" * 50)
    print(
        "SRAM hex payloads were extracted and validated during parsing "
        "(hex charset, 1024-hex-char length, CRC32) by boot_log_ingest.parse_boot_log; "
        "every capture below already passed those checks -- any that failed would have "
        "raised BootLogParseError."
    )
    validation_rows = []
    for board, captures in boards.items():
        bad_crc = sum(not c.metadata.crc32_ok for c in captures)
        validation_rows.append({"file": board, "valid_captures": len(captures) - bad_crc, "invalid_captures": bad_crc})
    validation_df = pd.DataFrame(validation_rows)
    print(validation_df.to_string(index=False))

    print()
    print("=" * 50)
    print("STEP 5 -- INTRA-DEVICE BER ANALYSIS")
    print("=" * 50)
    ber_df = step5_intra_device_ber(boards)
    ber_df.to_csv(_RESULTS_DIR / "intra_device_BER.csv", index=False)
    print(ber_df.groupby("node")["ber"].describe().to_string())

    print()
    print("=" * 50)
    print("STEP 6 -- INTER-DEVICE HAMMING DISTANCE")
    print("=" * 50)
    hd_df = step6_inter_device_hd(boards)
    hd_df.to_csv(_RESULTS_DIR / "inter_device_HD.csv", index=False)
    print(hd_df.to_string(index=False))

    print()
    print("=" * 50)
    print("STEP 7 -- STATISTICAL ANALYSIS")
    print("=" * 50)
    summary, stats_text = step7_statistics(ber_df, hd_df)
    print(stats_text)
    (_RESULTS_DIR / "statistics.txt").write_text(stats_text + "\n", encoding="utf-8")

    print()
    print("=" * 50)
    print("STEP 9 -- PLOTS")
    print("=" * 50)
    step9_plots(ber_df, hd_df, summary)
    print(f"wrote plots to {_PLOTS_DIR}")

    print()
    print("=" * 50)
    print("STEP 10 -- PAPER-READY REPORT")
    print("=" * 50)
    report_md = step10_report(boot_df, hd_df, summary)
    (_HERE / "E1_SRAM_PUF_Report.md").write_text(report_md, encoding="utf-8")
    print(f"wrote {_HERE / 'E1_SRAM_PUF_Report.md'}")

    print(f"\nAll results written under {_RESULTS_DIR}\n")


if __name__ == "__main__":
    main()
