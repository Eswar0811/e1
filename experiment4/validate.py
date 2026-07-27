"""Automated completeness/consistency validation for Experiment 4 (Tasks 6-7
of the guide-completion brief).

Produces ``experiment4_validation.md`` -- a PASS/FAIL table over 9 checks
covering protocol reuse, Experiment 2 integration, adaptive authentication,
the three attack evaluations, and report/figure/table completeness. Reads
only already-generated output (plus one small live functional smoke test
for "protocol reuse" -- see :func:`_check_protocol_reuse`'s docstring for
why a live check, not a diff, is the only meaningful way to verify
"unchanged" in a repo with no git history to compare against).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from experiment2.raw_capture import NoCaptureDataError, load_raw_captures
from experiment4.analysis_full import STATIC_RUN_FIGURES, STATIC_RUN_TABLES
from experiment4.config import Experiment4Config, load_experiment4_config
from experiment4.energy_denial import _FIGURES as ENERGY_DENIAL_FIGURES
from experiment4.energy_denial import Scenario, _slug
from experiment4.gateway import Gateway
from experiment4.replay_eval import _REPLAY_FIGURES as REPLAY_FIGURES
from experiment4.runner import (
    _build_puf_key_store,
    _build_sender,
    _process_through_gateway,
    _provision_nodes,
    build_fog_processor,
)
from experiment4.sim24h.plots import compute_mode_transitions
from fog.protocol.enums import AuthResult

_RAW_PRIMITIVES = ("idle", "puf", "ascon", "ecdh")

_REPLAY_TABLES = ("table_replay_statistics.csv", "table_replay_by_mode.csv", "table_replay_performance.csv")
_ENERGY_DENIAL_TABLES = (
    "table_energy_denial_summary.csv",
    "table_forgery_statistics.csv",
    "table_tampering_statistics.csv",
)

#: Required section headings/phrases (Task 5's literal list, mapped to the
#: headings this session's report generators actually emit).
_REQUIRED_REPORT_PHRASES = (
    ("methodology", "## Methodology"),
    ("benign results", "#### Benign Results"),
    ("flood without budget", "#### Flood Without Budget"),
    ("flood with budget", "#### Flood With Budget"),
    ("authentication statistics", "#### Authentication Statistics"),
    ("replay statistics", "## Replay Attack Evaluation"),
    ("forgery statistics", "#### Forgery Statistics"),
    ("tampering statistics", "#### Tampering Statistics"),
    ("mode statistics", "#### Mode Statistics"),
    ("discussion", "### Discussion"),
    ("limitations", "### Limitations"),
)


@dataclass(slots=True)
class ValidationCheck:
    name: str
    passed: bool
    detail: str


def _check_protocol_reuse(exp4_config: Experiment4Config) -> ValidationCheck:
    """Not a diff/hash (this repo has no git history to compare against):
    a live functional smoke test through the unmodified pipeline is the
    only meaningful way to verify "unchanged" -- build one real packet,
    confirm the fog authenticates it, resend those identical bytes, confirm
    the fog's real, unmodified ``fog.replay.protection.ReplayProtector``
    catches it. If any frozen component's behavior had actually changed,
    this would fail.
    """
    try:
        node_id = exp4_config.run.node_ids[0]
        devices = _provision_nodes(exp4_config, [node_id])
        puf_key_store = _build_puf_key_store(devices)
        processor, _exp4_engine = build_fog_processor(exp4_config, puf_key_store)
        gateway = Gateway(exp4_config.channel, seed=exp4_config.run.seed)
        sender = _build_sender(exp4_config, node_id, devices[node_id])
        telemetry = sender.read_telemetry("normal")
        packet = sender.build_data_packet(telemetry)
        raw = packet.serialize()

        outcome, _ = _process_through_gateway(raw, gateway, processor)
        if outcome is None or outcome.auth_result != AuthResult.AUTH_SUCCESS:
            reason = outcome.reason if outcome else "dropped"
            return ValidationCheck("protocol reuse", False, f"fresh packet did not authenticate: {reason}")

        replay_outcome, _ = _process_through_gateway(raw, gateway, processor)
        if replay_outcome is None or replay_outcome.auth_result != AuthResult.AUTH_REPLAY:
            got = replay_outcome.auth_result if replay_outcome else None
            return ValidationCheck("protocol reuse", False, f"replay of identical bytes was not caught (got {got})")

        return ValidationCheck("protocol reuse", True, "fresh packet -> AUTH_SUCCESS, identical resend -> AUTH_REPLAY")
    except Exception as exc:  # noqa: BLE001 - a validator must report, never crash the pipeline
        return ValidationCheck("protocol reuse", False, f"smoke test raised: {exc!r}")


def _check_experiment2_integration(experiment2_results_dir: Path | str) -> ValidationCheck:
    missing = []
    counts = {}
    for primitive in _RAW_PRIMITIVES:
        try:
            df = load_raw_captures(experiment2_results_dir, primitive)
            counts[primitive] = len(df)
            if len(df) == 0:
                missing.append(primitive)
        except NoCaptureDataError:
            missing.append(primitive)
            counts[primitive] = 0
    passed = not missing
    detail = f"real capture rows per primitive: {counts}" if passed else f"no real captures for: {missing}"
    return ValidationCheck("experiment 2 integration", passed, detail)


def _check_adaptive_authentication(output_root: Path) -> ValidationCheck:
    log_path = output_root / "report" / "energy_denial_logs" / f"{_slug(Scenario.FLOOD_WITH_BUDGET)}_log.csv"
    if not log_path.exists():
        return ValidationCheck("adaptive authentication", False, f"missing {log_path}")
    df = pd.read_csv(log_path)
    modes_seen = set(df["Mode"])
    transitions = compute_mode_transitions(df)
    passed = modes_seen == {"FULL", "NORMAL", "LIGHT"} and len(transitions) > 0
    detail = f"modes seen: {sorted(modes_seen)}, transition types: {len(transitions)}"
    return ValidationCheck("adaptive authentication", passed, detail)


def _check_attack_table(name: str, table_path: Path, rate_column: str = "Detection Rate (%)") -> ValidationCheck:
    """Forgery/tampering tables are wide (one row, ``rate_column`` among
    its columns)."""
    if not table_path.exists():
        return ValidationCheck(name, False, f"missing {table_path}")
    df = pd.read_csv(table_path)
    if df.empty or rate_column not in df.columns:
        return ValidationCheck(name, False, f"{table_path} has no usable {rate_column!r} column")
    value = df[rate_column].iloc[0]
    passed = pd.notna(value)
    detail = f"{rate_column} = {value}"
    return ValidationCheck(name, passed, detail)


def _check_replay_table(table_path: Path, metric: str = "Detection Rate (%)") -> ValidationCheck:
    """The replay summary table (unlike forgery/tampering) is key-value
    (``Metric``/``Value`` columns, one row per metric -- see
    ``experiment4.replay_eval.write_table_replay_statistics``)."""
    name = "replay evaluation"
    if not table_path.exists():
        return ValidationCheck(name, False, f"missing {table_path}")
    df = pd.read_csv(table_path)
    if not {"Metric", "Value"}.issubset(df.columns):
        return ValidationCheck(name, False, f"{table_path} is not a Metric/Value table")
    matching = df.loc[df["Metric"] == metric, "Value"]
    if matching.empty:
        return ValidationCheck(name, False, f"{table_path} has no {metric!r} row")
    value = matching.iloc[0]
    passed = pd.notna(value)
    detail = f"{metric} = {value}"
    return ValidationCheck(name, passed, detail)


def _check_report_completeness(report_path: Path) -> ValidationCheck:
    if not report_path.exists():
        return ValidationCheck("report completeness", False, f"missing {report_path}")
    text = report_path.read_text(encoding="utf-8")
    missing = [label for label, phrase in _REQUIRED_REPORT_PHRASES if phrase not in text]
    passed = not missing
    detail = "all required sections present" if passed else f"missing sections: {missing}"
    return ValidationCheck("report completeness", passed, detail)


def _all_figure_paths(plots_dir: Path) -> list[Path]:
    stems = list(STATIC_RUN_FIGURES) + list(REPLAY_FIGURES) + list(ENERGY_DENIAL_FIGURES)
    paths = [plots_dir / stem for stem in stems]  # .png stems already
    paths += [plots_dir / Path(stem).with_suffix(".pdf") for stem in stems]
    return paths


def _check_figure_completeness(output_root: Path) -> ValidationCheck:
    plots_dir = output_root / "plots"
    paths = _all_figure_paths(plots_dir)
    missing = [str(p) for p in paths if not p.exists()]
    passed = not missing
    detail = f"{len(paths) - len(missing)}/{len(paths)} figure files present"
    if not passed:
        detail += f"; missing: {missing[:5]}"
    return ValidationCheck("figure completeness", passed, detail)


def _check_table_completeness(output_root: Path) -> ValidationCheck:
    tables_dir = output_root / "tables"
    stems = list(STATIC_RUN_TABLES) + list(_REPLAY_TABLES) + list(_ENERGY_DENIAL_TABLES)
    paths = [tables_dir / stem for stem in stems]
    missing = [str(p) for p in paths if not p.exists()]
    passed = not missing
    detail = f"{len(paths) - len(missing)}/{len(paths)} table files present"
    if not passed:
        detail += f"; missing: {missing}"
    return ValidationCheck("table completeness", passed, detail)


def validate_experiment4(
    output_root: Path | str,
    *,
    exp4_config: Experiment4Config | None = None,
    experiment2_results_dir: Path | str = "experiment2/results",
) -> list[ValidationCheck]:
    output_root = Path(output_root)
    cfg = exp4_config if exp4_config is not None else load_experiment4_config()
    report_path = output_root / "report" / "experiment4_report.md"

    tables_dir = output_root / "tables"
    return [
        _check_protocol_reuse(cfg),
        _check_experiment2_integration(experiment2_results_dir),
        _check_adaptive_authentication(output_root),
        _check_replay_table(tables_dir / "table_replay_statistics.csv"),
        _check_attack_table("forgery evaluation", tables_dir / "table_forgery_statistics.csv"),
        _check_attack_table("tampering evaluation", tables_dir / "table_tampering_statistics.csv"),
        _check_report_completeness(report_path),
        _check_figure_completeness(output_root),
        _check_table_completeness(output_root),
    ]


def render_validation_report(checks: list[ValidationCheck]) -> str:
    overall_pass = all(c.passed for c in checks)
    lines = [
        "# Experiment 4 -- Validation Report",
        "",
        f"## Overall: {'PASS' if overall_pass else 'FAIL'}",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
    ]
    for check in checks:
        result = "PASS" if check.passed else "FAIL"
        lines.append(f"| {check.name} | {result} | {check.detail} |")
    lines.append("")
    return "\n".join(lines)


def write_validation_report(checks: list[ValidationCheck], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_validation_report(checks), encoding="utf-8")
    return out_path
