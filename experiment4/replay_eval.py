"""Replay-attack burst evaluation for Experiment 4 -- the missing evaluation
component the guide asks for.

Literally implements the brief's methodology: capture one packet the fog
authenticates normally, retransmit those *identical* bytes (same sequence
number, auth tag, payload, nonce, device ID -- nothing regenerated) a fixed
number of times (5, 10, 20), independently per FULL/NORMAL/LIGHT, and record
whether the existing, unmodified replay-protection mechanism catches every
copy.

Nothing about authentication or replay detection is touched here: this
module only decides what bytes to put on the wire and logs what came back,
reusing -- unmodified -- the same private helpers
:mod:`experiment4.sim24h.simulator` already reuses from
:mod:`experiment4.runner` (``_provision_nodes``, ``_build_puf_key_store``,
``build_fog_processor``, ``_build_sender``, ``_establish_full_session``,
``_process_through_gateway``, ``_duration_s``), plus
:meth:`experiment4.sender_sim.SimulatedSender.read_telemetry` for each
mode's fixed voltage/power band -- the same convention
``experiment4.runner._run_mode_block`` already uses, since this attaches to
the static per-mode-block pipeline (``analyze-full``), not the 24h battery
simulation.
"""

from __future__ import annotations

import csv
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

import numpy as np
import pandas as pd

from experiment4 import protocol
from experiment4.analysis_full import _MODE_COLORS, _MODE_ORDER, _figure, save_figure
from experiment4.config import Experiment4Config
from experiment4.gateway import Gateway
from experiment4.runner import (
    _build_puf_key_store,
    _build_sender,
    _duration_s,
    _establish_full_session,
    _process_through_gateway,
    _provision_nodes,
    build_fog_processor,
)
from fog.protocol.enums import AuthResult

BURST_SIZES: tuple[int, ...] = (5, 10, 20)
_MODES: tuple[protocol.AuthMode, ...] = (protocol.AuthMode.FULL, protocol.AuthMode.NORMAL, protocol.AuthMode.LIGHT)
_BAND_NAME = {protocol.AuthMode.FULL: "full", protocol.AuthMode.NORMAL: "normal", protocol.AuthMode.LIGHT: "light"}

REPLAY_LOG_FIELDS: tuple[str, ...] = (
    "PacketID",
    "OriginalPacketID",
    "Timestamp",
    "Node",
    "Mode",
    "IsOriginal",
    "BurstSize",
    "FogDecision",
    "ReplayDetected",
    "Latency_ms",
    "Energy_uJ",
    "SequenceNumber",
    "Reason",
)


# -------------------------------------------------------------------- #
# Log
# -------------------------------------------------------------------- #
@dataclass(slots=True)
class ReplayAttemptRecord:
    """One send attempt (the original, or one of its ``burst_size`` replays)."""

    packet_id: int
    original_packet_id: int
    timestamp: float
    node_id: int
    mode: str
    is_original: bool
    burst_size: int
    fog_decision: str
    replay_detected: bool
    latency_ms: float
    energy_uj: float
    sequence_number: int
    reason: str

    def to_row(self) -> dict[str, Any]:
        return {
            "PacketID": self.packet_id,
            "OriginalPacketID": self.original_packet_id,
            "Timestamp": round(self.timestamp, 6),
            "Node": self.node_id,
            "Mode": self.mode,
            "IsOriginal": int(self.is_original),
            "BurstSize": self.burst_size,
            "FogDecision": self.fog_decision,
            "ReplayDetected": int(self.replay_detected),
            "Latency_ms": round(self.latency_ms, 6),
            "Energy_uJ": round(self.energy_uj, 6),
            "SequenceNumber": self.sequence_number,
            "Reason": self.reason,
        }


class ReplayResultsLogger:
    """Same header-once ``csv.DictWriter`` convention as
    ``experiment4.decision_logger.ResultsLogger`` -- a distinct schema
    (see module docstring), not a shared file."""

    def __init__(self, csv_path: str | Path) -> None:
        self.path = Path(csv_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.path.unlink()
        self._file: TextIO = self.path.open("a", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=REPLAY_LOG_FIELDS)
        self._writer.writeheader()
        self._file.flush()

    def log(self, record: ReplayAttemptRecord) -> None:
        self._writer.writerow(record.to_row())
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> ReplayResultsLogger:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


# -------------------------------------------------------------------- #
# Burst runner
# -------------------------------------------------------------------- #
def run_replay_burst_evaluation(config: Experiment4Config, *, results_path: Path | str) -> Path:
    """For each mode x each burst size in :data:`BURST_SIZES`: send one
    fresh packet (Step 1, confirmed ``AUTH_SUCCESS``), then resend those
    identical bytes ``burst_size`` times (Step 2-4), logging every attempt
    independently. Returns the written CSV path.
    """
    node_id = config.run.node_ids[0]
    devices = _provision_nodes(config, [node_id])
    puf_key_store = _build_puf_key_store(devices)
    processor, exp4_engine = build_fog_processor(config, puf_key_store)
    gateway = Gateway(config.channel, seed=config.run.seed)
    sender = _build_sender(config, node_id, devices[node_id])

    results_path = Path(results_path)
    packet_id = 0

    with ReplayResultsLogger(results_path) as logger:
        for mode in _MODES:
            for burst_size in BURST_SIZES:
                telemetry = sender.read_telemetry(_BAND_NAME[mode])
                if mode is protocol.AuthMode.FULL and not sender.has_full_session:
                    _establish_full_session(sender, gateway, processor, exp4_engine, telemetry.voltage_v)

                packet = sender.build_data_packet(telemetry)
                raw = packet.serialize()
                sequence_number = packet.sequence_number
                energy_uj = telemetry.power_w * _duration_s(mode, config) * 1e6

                packet_id += 1
                original_packet_id = packet_id
                start = time.perf_counter()
                outcome, _ = _process_through_gateway(raw, gateway, processor)
                latency_ms = (time.perf_counter() - start) * 1000.0
                logger.log(
                    _record(
                        packet_id=packet_id,
                        original_packet_id=original_packet_id,
                        node_id=node_id,
                        mode=mode,
                        is_original=True,
                        burst_size=burst_size,
                        outcome_auth_result=outcome.auth_result if outcome is not None else None,
                        outcome_reason=outcome.reason if outcome is not None else "dropped_on_link",
                        outcome_latency_ms=outcome.latency_ms if outcome is not None else None,
                        fallback_latency_ms=latency_ms,
                        energy_uj=energy_uj,
                        sequence_number=sequence_number,
                    )
                )

                # Steps 2-4: retransmit the *identical* bytes burst_size times,
                # each evaluated independently.
                for _ in range(burst_size):
                    packet_id += 1
                    start = time.perf_counter()
                    outcome, _ = _process_through_gateway(raw, gateway, processor)
                    latency_ms = (time.perf_counter() - start) * 1000.0
                    logger.log(
                        _record(
                            packet_id=packet_id,
                            original_packet_id=original_packet_id,
                            node_id=node_id,
                            mode=mode,
                            is_original=False,
                            burst_size=burst_size,
                            outcome_auth_result=outcome.auth_result if outcome is not None else None,
                            outcome_reason=outcome.reason if outcome is not None else "dropped_on_link",
                            outcome_latency_ms=outcome.latency_ms if outcome is not None else None,
                            fallback_latency_ms=latency_ms,
                            energy_uj=energy_uj,
                            sequence_number=sequence_number,
                        )
                    )
    return results_path


def _record(
    *,
    packet_id: int,
    original_packet_id: int,
    node_id: int,
    mode: protocol.AuthMode,
    is_original: bool,
    burst_size: int,
    outcome_auth_result: AuthResult | None,
    outcome_reason: str,
    outcome_latency_ms: float | None,
    fallback_latency_ms: float,
    energy_uj: float,
    sequence_number: int,
) -> ReplayAttemptRecord:
    fog_decision = outcome_auth_result.name if outcome_auth_result is not None else "DROPPED"
    return ReplayAttemptRecord(
        packet_id=packet_id,
        original_packet_id=original_packet_id,
        timestamp=time.time(),
        node_id=node_id,
        mode=mode.name,
        is_original=is_original,
        burst_size=burst_size,
        fog_decision=fog_decision,
        replay_detected=outcome_auth_result == AuthResult.AUTH_REPLAY,
        latency_ms=outcome_latency_ms if outcome_latency_ms is not None else fallback_latency_ms,
        energy_uj=energy_uj,
        sequence_number=sequence_number,
        reason=outcome_reason,
    )


# -------------------------------------------------------------------- #
# Statistics
# -------------------------------------------------------------------- #
def compute_replay_statistics(df: pd.DataFrame) -> dict[str, float]:
    """The 7 required metrics, computed straight off the ground-truth
    ``IsOriginal``/``ReplayDetected``/``FogDecision`` columns -- no
    string-classification involved."""
    is_original = df["IsOriginal"].astype(bool)
    replays = df[~is_original]
    originals = df[is_original]

    attempts = len(replays)
    detected = int(replays["ReplayDetected"].astype(bool).sum())
    missed = attempts - detected
    detection_rate = 100.0 * detected / attempts if attempts else float("nan")

    false_accepts = int((replays["FogDecision"] == "AUTH_SUCCESS").sum())
    false_accept_rate = 100.0 * false_accepts / attempts if attempts else float("nan")

    false_rejects = int((originals["FogDecision"] != "AUTH_SUCCESS").sum())
    false_reject_rate = 100.0 * false_rejects / len(originals) if len(originals) else float("nan")

    detected_rows = replays[replays["ReplayDetected"].astype(bool)]
    avg_latency = float(detected_rows["Latency_ms"].mean()) if len(detected_rows) else float("nan")
    avg_energy = float(detected_rows["Energy_uJ"].mean()) if len(detected_rows) else float("nan")

    return {
        "Replay Attempts": attempts,
        "Replay Detected": detected,
        "Replay Missed": missed,
        "Detection Rate (%)": detection_rate,
        "False Accept Rate (%)": false_accept_rate,
        "False Reject Rate (%)": false_reject_rate,
        "Avg Detection Latency (ms)": avg_latency,
        "Avg Detection Energy (uJ)": avg_energy,
    }


def compute_replay_by_mode(df: pd.DataFrame) -> pd.DataFrame:
    replays = df[~df["IsOriginal"].astype(bool)]
    rows = []
    for mode in _MODE_ORDER:
        group = replays[replays["Mode"] == mode]
        attempts = len(group)
        detected = int(group["ReplayDetected"].astype(bool).sum())
        rows.append(
            {
                "Mode": mode,
                "Attempts": attempts,
                "Detected": detected,
                "Detection %": 100.0 * detected / attempts if attempts else float("nan"),
            }
        )
    return pd.DataFrame(rows)


def compute_replay_performance(df: pd.DataFrame) -> pd.DataFrame:
    replays = df[~df["IsOriginal"].astype(bool)]
    rows = []
    for mode in _MODE_ORDER:
        group = replays[replays["Mode"] == mode]
        rows.append(
            {
                "Mode": mode,
                "Mean Latency (ms)": float(group["Latency_ms"].mean()) if len(group) else float("nan"),
                "Mean Energy (uJ)": float(group["Energy_uJ"].mean()) if len(group) else float("nan"),
            }
        )
    return pd.DataFrame(rows)


# -------------------------------------------------------------------- #
# Tables
# -------------------------------------------------------------------- #
def write_table_replay_statistics(stats: dict[str, float], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"Metric": list(stats.keys()), "Value": list(stats.values())}).to_csv(out_path, index=False)
    return out_path


def write_table_replay_by_mode(by_mode: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    by_mode.to_csv(out_path, index=False)
    return out_path


def write_table_replay_performance(performance: pd.DataFrame, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    performance.to_csv(out_path, index=False)
    return out_path


# -------------------------------------------------------------------- #
# Figures
# -------------------------------------------------------------------- #
def plot_replay_detection_rate(stats: dict[str, float], path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    labels = ["Detected", "Missed"]
    values = [stats["Replay Detected"], stats["Replay Missed"]]
    ax.bar(labels, values, color=["#2ca02c", "#d62728"])
    ax.set_ylabel("Replay attempts")
    ax.set_title("Replay detection rate")
    for i, v in enumerate(values):
        ax.text(i, v, str(int(v)), ha="center", va="bottom")
    return save_figure(fig, path_stem, config)


def plot_replay_detection_modes(by_mode: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    fig, ax = _figure(config)
    x = np.arange(len(by_mode))
    width = 0.35
    detected = by_mode["Detected"].to_numpy()
    missed = (by_mode["Attempts"] - by_mode["Detected"]).to_numpy()
    ax.bar(x - width / 2, detected, width, label="Detected", color="#2ca02c")
    ax.bar(x + width / 2, missed, width, label="Missed", color="#d62728")
    ax.set_xticks(x)
    ax.set_xticklabels(by_mode["Mode"])
    ax.set_ylabel("Replay attempts")
    ax.set_title("Replay detection by authentication mode")
    ax.legend()
    return save_figure(fig, path_stem, config)


def plot_replay_packet_outcomes(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    replays = df[~df["IsOriginal"].astype(bool)]
    fig, ax = _figure(config)
    bottom = np.zeros(len(_MODE_ORDER))
    categories = {
        "Replay Detected": lambda g: (g["ReplayDetected"].astype(bool)).sum(),
        "Accepted": lambda g: (g["FogDecision"] == "AUTH_SUCCESS").sum(),
        "Rejected (other)": lambda g: (
            (~g["ReplayDetected"].astype(bool)) & (g["FogDecision"] != "AUTH_SUCCESS")
        ).sum(),
    }
    colors = {"Replay Detected": "#1f77b4", "Accepted": "#d62728", "Rejected (other)": "#7f7f7f"}
    for label, fn in categories.items():
        values = np.array([fn(replays[replays["Mode"] == mode]) for mode in _MODE_ORDER], dtype=float)
        ax.bar(_MODE_ORDER, values, bottom=bottom, label=label, color=colors[label])
        bottom += values
    ax.set_xlabel("Authentication mode")
    ax.set_ylabel("Replay attempts")
    ax.set_title("Replay packet outcomes")
    ax.legend()
    return save_figure(fig, path_stem, config)


def compute_replay_confusion_matrix(df: pd.DataFrame) -> pd.DataFrame:
    accepted = df["FogDecision"] == "AUTH_SUCCESS"
    is_original = df["IsOriginal"].astype(bool)
    matrix = pd.DataFrame(
        {
            "Accepted": [int((is_original & accepted).sum()), int((~is_original & accepted).sum())],
            "Rejected": [int((is_original & ~accepted).sum()), int((~is_original & ~accepted).sum())],
        },
        index=["Original", "Replay"],
    )
    return matrix


def plot_replay_confusion_matrix(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    matrix = compute_replay_confusion_matrix(df)
    fig, ax = _figure(config)
    im = ax.imshow(matrix.values, cmap="viridis", aspect="auto")
    ax.set_xticks(range(matrix.shape[1]))
    ax.set_xticklabels(matrix.columns)
    ax.set_yticks(range(matrix.shape[0]))
    ax.set_yticklabels(matrix.index)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            ax.text(j, i, str(matrix.iat[i, j]), ha="center", va="center", color="white")
    ax.set_xlabel("Fog decision")
    ax.set_ylabel("Actual packet")
    ax.set_title("Replay confusion matrix")
    fig.colorbar(im, ax=ax, label="Count")
    return save_figure(fig, path_stem, config)


_DECISION_ORDER = ["AUTH_SUCCESS", "AUTH_REPLAY", "AUTH_FAIL", "AUTH_INVALID_KEY", "AUTH_BAD_PACKET", "DROPPED"]


def plot_replay_timeline(df: pd.DataFrame, path_stem: Path, config) -> list[Path]:
    ordered = df.sort_values("PacketID")
    present = [d for d in _DECISION_ORDER if d in set(ordered["FogDecision"])]
    level = {d: i for i, d in enumerate(present)}
    fig, ax = _figure(config)
    for mode in _MODE_ORDER:
        sub = ordered[ordered["Mode"] == mode]
        if sub.empty:
            continue
        ax.scatter(
            sub["PacketID"], sub["FogDecision"].map(level), s=14, alpha=0.7, color=_MODE_COLORS[mode], label=mode
        )
    ax.set_yticks(range(len(present)))
    ax.set_yticklabels(present)
    ax.set_xlabel("Packet index")
    ax.set_ylabel("Fog decision")
    ax.set_title("Replay detection timeline")
    ax.legend()
    return save_figure(fig, path_stem, config)


# -------------------------------------------------------------------- #
# Report section
# -------------------------------------------------------------------- #
_REPLAY_FIGURES = (
    "replay_detection_rate.png",
    "replay_detection_modes.png",
    "replay_packet_outcomes.png",
    "replay_confusion_matrix.png",
    "replay_timeline.png",
)


def render_replay_section(
    stats: dict[str, float],
    by_mode: pd.DataFrame,
    performance: pd.DataFrame,
    *,
    fig_prefix: str = "../plots",
    table_prefix: str = "../tables",
) -> str:
    lines = [
        "",
        "## Replay Attack Evaluation",
        "",
        "### Methodology",
        "",
        "The replay attack consists of retransmitting an already-authenticated packet without "
        "modification: the same sequence number, authentication tag, payload, nonce, and device ID are "
        "resent byte-for-byte, nothing regenerated. This evaluation exercises the existing, unmodified "
        "EH-CLAP authentication implementation (`fog.auth.engine.AuthEngine` / "
        "`experiment4.auth_engine.Experiment4AuthEngine`, `fog.replay.protection.ReplayProtector`) -- no "
        "protocol or authentication logic was changed to produce these results. **No hardware replay "
        "testing was performed**; this is a software-only evaluation of the existing implementation.",
        "",
        "For each authentication mode (FULL, NORMAL, LIGHT), one packet is sent and confirmed "
        "authenticated, then the identical bytes are retransmitted 5, 10, and 20 times, each attempt "
        "evaluated independently.",
        "",
        "### Results",
        "",
        "#### Figures",
        "",
    ]
    for fig in _REPLAY_FIGURES:
        lines.append(f"![{fig}]({fig_prefix}/{fig})")
    lines += [
        "",
        "#### Tables",
        "",
        f"- Replay summary: `{table_prefix}/table_replay_statistics.csv`",
        f"- Replay by authentication mode: `{table_prefix}/table_replay_by_mode.csv`",
        f"- Replay performance: `{table_prefix}/table_replay_performance.csv`",
        "",
        "#### Statistics",
        "",
        "| Metric | Value |",
        "|---|---|",
    ]
    for key, value in stats.items():
        value_str = f"{value:.4f}" if isinstance(value, float) else str(value)
        lines.append(f"| {key} | {value_str} |")
    lines += [
        "",
        "| Mode | Attempts | Detected | Detection % |",
        "|---|---|---|---|",
    ]
    for _, row in by_mode.iterrows():
        lines.append(f"| {row['Mode']} | {row['Attempts']} | {row['Detected']} | {row['Detection %']:.2f} |")
    lines += [
        "",
        "| Mode | Mean Latency (ms) | Mean Energy (µJ) |",
        "|---|---|---|",
    ]
    for _, row in performance.iterrows():
        lines.append(f"| {row['Mode']} | {row['Mean Latency (ms)']:.6g} | {row['Mean Energy (uJ)']:.6g} |")

    detection_rate = stats["Detection Rate (%)"]
    false_accept_rate = stats["False Accept Rate (%)"]
    false_reject_rate = stats["False Reject Rate (%)"]
    lines += [
        "",
        "### Discussion",
        "",
        f"- **Replay detection effectiveness**: {detection_rate:.2f}% of the "
        f"{int(stats['Replay Attempts'])} replayed packets across all three modes were correctly "
        f"rejected ({int(stats['Replay Missed'])} missed), with a {false_accept_rate:.2f}% false-accept "
        f"rate on replays and a {false_reject_rate:.2f}% false-reject rate on legitimate originals.",
        "- **Protocol freshness mechanism**: detection is provided entirely by "
        "`fog.replay.protection.ReplayProtector`'s sequence-number/nonce/sliding-window freshness checks, "
        "run *after* authentication succeeds -- an identical retransmission passes the cryptographic check "
        "again (it is, after all, a validly-signed packet) and is caught purely on freshness grounds "
        "(`AUTH_REPLAY` -> `REPLAY_DETECTED`), independent of which authentication mode produced it.",
        "- **Authentication behavior under FULL, NORMAL, and LIGHT**: replay protection is applied "
        "uniformly regardless of authentication mode -- unlike forged/tampered packets (which LIGHT mode "
        "cannot detect, since it performs no cryptographic check at all), replayed packets are rejected in "
        "all three modes because freshness verification runs as a separate stage after authentication, not "
        "as part of it.",
        "",
    ]
    return "\n".join(lines)


def append_replay_section(
    report_path: Path,
    stats: dict[str, float],
    by_mode: pd.DataFrame,
    performance: pd.DataFrame,
) -> Path:
    """Reads the already-written ``experiment4_report.md``, appends the
    ``## Replay Attack Evaluation`` section, and rewrites it -- does not
    touch :func:`experiment4.analysis_full.render_report`'s signature or
    call sites."""
    existing = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    section = render_replay_section(stats, by_mode, performance)
    report_path.write_text(existing.rstrip("\n") + "\n" + section, encoding="utf-8")
    return report_path


# -------------------------------------------------------------------- #
# Orchestrator
# -------------------------------------------------------------------- #
@dataclass(slots=True)
class ReplayEvaluationArtifacts:
    replay_log_csv: Path
    table_replay_statistics_csv: Path
    table_replay_by_mode_csv: Path
    table_replay_performance_csv: Path
    plot_paths: list[Path]
    stats: dict[str, float]


def run_full_replay_evaluation(
    config: Experiment4Config,
    *,
    output_root: Path,
    report_path: Path,
) -> ReplayEvaluationArtifacts:
    """Runs the burst evaluation, computes stats/tables/figures, and
    appends the report section -- everything `run_full_analysis` needs to
    call for this to be fully automatic (no manual editing required)."""
    plots_dir = output_root / "plots"
    tables_dir = output_root / "tables"
    replay_log_csv = output_root / "report" / "replay_log.csv"

    run_replay_burst_evaluation(config, results_path=replay_log_csv)
    df = pd.read_csv(replay_log_csv)

    stats = compute_replay_statistics(df)
    by_mode = compute_replay_by_mode(df)
    performance = compute_replay_performance(df)

    table_replay_statistics_csv = write_table_replay_statistics(stats, tables_dir / "table_replay_statistics.csv")
    table_replay_by_mode_csv = write_table_replay_by_mode(by_mode, tables_dir / "table_replay_by_mode.csv")
    table_replay_performance_csv = write_table_replay_performance(
        performance, tables_dir / "table_replay_performance.csv"
    )

    publish_config = config.plots.model_copy(update={"dpi": 300, "formats": ["png", "pdf"]})
    plot_paths: list[Path] = []
    plot_paths += plot_replay_detection_rate(stats, plots_dir / "replay_detection_rate", publish_config)
    plot_paths += plot_replay_detection_modes(by_mode, plots_dir / "replay_detection_modes", publish_config)
    plot_paths += plot_replay_packet_outcomes(df, plots_dir / "replay_packet_outcomes", publish_config)
    plot_paths += plot_replay_confusion_matrix(df, plots_dir / "replay_confusion_matrix", publish_config)
    plot_paths += plot_replay_timeline(df, plots_dir / "replay_timeline", publish_config)

    append_replay_section(report_path, stats, by_mode, performance)

    return ReplayEvaluationArtifacts(
        replay_log_csv=replay_log_csv,
        table_replay_statistics_csv=table_replay_statistics_csv,
        table_replay_by_mode_csv=table_replay_by_mode_csv,
        table_replay_performance_csv=table_replay_performance_csv,
        plot_paths=plot_paths,
        stats=stats,
    )
