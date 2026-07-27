"""Experiment 1 -- pipeline orchestration: ties capture -> enrollment ->
helper data -> reconstruction -> metrics together and writes every CSV
:mod:`experiment1.report`/:mod:`experiment1.plots` read.

Each stage is idempotent and self-healing: :func:`analyze` (and the
``all`` CLI command) will run enrollment/reconstruction for a board on
demand if their output files aren't already on disk, but
``ehclap-puf enroll``/``reconstruct`` can also be run standalone for
finer-grained control -- both paths produce identical files.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from experiment1.config import Experiment1Config, resolve_path
from experiment1.enrollment import EnrollmentEngine, HelperDataGenerator, build_ecc
from experiment1.metrics import MetricsEngine
from experiment1.models import (
    BoardSummary,
    CaptureMetadata,
    EnrollmentMetadata,
    EnrollmentResult,
    HelperData,
    RawCapture,
)
from experiment1.reconstruction import KeyDerivation, ReconstructionEngine

logger = logging.getLogger(__name__)


def _board_dir(config: Experiment1Config, board: str) -> Path:
    path = resolve_path(Path(config.output.output_dir)) / board
    path.mkdir(parents=True, exist_ok=True)
    return path


def _raw_board_dir(config: Experiment1Config, board: str) -> Path:
    return resolve_path(Path(config.output.raw_dir)) / board


def load_board_captures(config: Experiment1Config, board: str) -> list[RawCapture]:
    """Reload every persisted ``capture_NNNN.bin``/``.json`` pair for ``board``."""
    raw_dir = _raw_board_dir(config, board)
    if not raw_dir.exists():
        raise FileNotFoundError(f"no raw captures found for {board} under {raw_dir} -- run `ehclap-puf capture` first")

    captures: list[RawCapture] = []
    for json_path in sorted(raw_dir.glob("capture_*.json")):
        meta_dict = json.loads(json_path.read_text(encoding="utf-8"))
        bin_path = json_path.with_suffix(".bin")
        raw_bytes = bin_path.read_bytes()
        bits = np.unpackbits(np.frombuffer(raw_bytes, dtype=np.uint8))[: meta_dict["bit_length"]]
        metadata = CaptureMetadata(**meta_dict)
        captures.append(RawCapture(bits=bits, metadata=metadata))
    if not captures:
        raise FileNotFoundError(f"no captures found for {board} under {raw_dir}")
    return captures


def enroll_board(
    config: Experiment1Config, board: str, captures: list[RawCapture] | None = None
) -> tuple[EnrollmentResult, HelperData, bytes]:
    """Majority-vote enrollment + helper data + reference key for one board, persisted to disk."""
    captures = captures if captures is not None else load_board_captures(config, board)
    out_dir = _board_dir(config, board)

    enrollment_engine = EnrollmentEngine(config)
    enrollment = enrollment_engine.enroll(captures, board=board)
    EnrollmentEngine.save(enrollment, out_dir)

    helper_generator = HelperDataGenerator(config)
    rng = np.random.default_rng(config.simulation.seed + sum(board.encode("utf-8")))
    helper, secret_bits = helper_generator.generate(enrollment, rng=rng)
    HelperDataGenerator.save(helper, out_dir)

    key_derivation = KeyDerivation(config.key_derivation)
    reference_key = key_derivation.derive(secret_bits)
    (out_dir / "reference_key.hex").write_text(reference_key.hex(), encoding="utf-8")

    logger.info(
        "enrolled %s: %d/%d reliable bits, ecc=%s, reference_key=%s...",
        board,
        enrollment.reliable_bit_count,
        enrollment.num_bits,
        helper.ecc_name,
        reference_key.hex()[:8],
    )
    return enrollment, helper, reference_key


def _load_enrollment(config: Experiment1Config, board: str) -> EnrollmentResult:
    out_dir = _board_dir(config, board)
    csv_path = out_dir / "reference.csv"
    if not csv_path.exists():
        enrollment, _, _ = enroll_board(config, board)
        return enrollment
    captures = load_board_captures(config, board)
    metadata = EnrollmentMetadata(
        board=board,
        capture_count=len(captures),
        bit_length=captures[0].num_bits,
        majority_threshold=config.majority_threshold,
    )
    return EnrollmentEngine.load_reference(csv_path, metadata)


def _load_helper_and_key(config: Experiment1Config, board: str) -> tuple[HelperData, bytes]:
    out_dir = _board_dir(config, board)
    helper_path = out_dir / "helper_data.json"
    key_path = out_dir / "reference_key.hex"
    if not helper_path.exists() or not key_path.exists():
        _, helper, reference_key = enroll_board(config, board)
        return helper, reference_key
    return HelperDataGenerator.load(helper_path), bytes.fromhex(key_path.read_text(encoding="utf-8"))


def reconstruct_board(
    config: Experiment1Config,
    board: str,
    captures: list[RawCapture] | None = None,
    helper: HelperData | None = None,
    reference_key: bytes | None = None,
) -> pd.DataFrame:
    """Attempt ECC reconstruction against every fresh capture; persist ``reconstruction.csv``."""
    captures = captures if captures is not None else load_board_captures(config, board)
    if helper is None or reference_key is None:
        helper, reference_key = _load_helper_and_key(config, board)

    ecc = build_ecc(config.ecc)
    key_derivation = KeyDerivation(config.key_derivation)
    engine = ReconstructionEngine(ecc, key_derivation)

    rows = []
    for capture in captures:
        result = engine.reconstruct(capture, helper)
        key_match = result.device_key is not None and result.device_key == reference_key
        rows.append(
            {
                "board": board,
                "capture_index": capture.metadata.capture_index,
                "success": result.success,
                "residual_errors": result.residual_errors,
                "confidence": result.confidence,
                "key_match": key_match,
            }
        )
    df = pd.DataFrame(rows)

    out_path = _board_dir(config, board) / "reconstruction.csv"
    df.to_csv(out_path, index=False)
    logger.info(
        "reconstructed %s: %d/%d checksum matches, %d/%d key matches",
        board,
        int(df["success"].sum()),
        len(df),
        int(df["key_match"].sum()),
        len(df),
    )
    return df


def analyze(config: Experiment1Config, boards: list[str] | None = None) -> pd.DataFrame:
    """Full cross-board analysis: intra-device BER, inter-device HD, key-match
    rate, and stability -- writes ``summary.csv``, ``ber_per_capture.csv``,
    and ``hd_matrix.csv`` under ``output.output_dir``.
    """
    targets = boards if boards is not None else config.boards
    results_dir = resolve_path(Path(config.output.output_dir))
    results_dir.mkdir(parents=True, exist_ok=True)

    references: dict[str, np.ndarray] = {}
    ber_rows: list[dict[str, object]] = []
    board_ber: dict[str, list[float]] = {}
    key_match_rate: dict[str, float] = {}

    for board in targets:
        enrollment = _load_enrollment(config, board)
        references[board] = enrollment.reference_bits

        captures = load_board_captures(config, board)
        ber_values = MetricsEngine.intra_device_ber(enrollment.reference_bits, [c.bits for c in captures])
        board_ber[board] = ber_values
        for capture, ber in zip(captures, ber_values):
            ber_rows.append({"board": board, "capture_index": capture.metadata.capture_index, "ber": ber})

        recon_path = _board_dir(config, board) / "reconstruction.csv"
        recon_df = (
            pd.read_csv(recon_path) if recon_path.exists() else reconstruct_board(config, board, captures=captures)
        )
        key_match_rate[board] = float(recon_df["key_match"].mean()) if len(recon_df) else 0.0

    hd_matrix = MetricsEngine.inter_device_hd(references)
    hd_matrix.to_csv(results_dir / "hd_matrix.csv")

    ber_df = pd.DataFrame(ber_rows)
    ber_df.to_csv(results_dir / "ber_per_capture.csv", index=False)

    summaries: list[BoardSummary] = []
    for board in targets:
        ber_stats = MetricsEngine.stability(board_ber[board], config.confidence_level)
        other_boards = [b for b in targets if b != board]
        mean_inter_hd = float(hd_matrix.loc[board, other_boards].mean()) if other_boards else 0.0
        summaries.append(
            BoardSummary(
                board=board,
                ber_stats=ber_stats,
                mean_inter_hd=mean_inter_hd,
                key_match_rate=key_match_rate[board],
                stability=1.0 - ber_stats.mean if not np.isnan(ber_stats.mean) else float("nan"),
            )
        )

    summary_df = pd.DataFrame(
        [
            {
                "board": s.board,
                "ber_mean": s.ber_stats.mean,
                "ber_std": s.ber_stats.std,
                "ber_ci_low": s.ber_stats.ci_low,
                "ber_ci_high": s.ber_stats.ci_high,
                "mean_inter_hd": s.mean_inter_hd,
                "key_match_rate": s.key_match_rate,
                "stability": s.stability,
                "n_captures": s.ber_stats.n,
            }
            for s in summaries
        ]
    )
    summary_df.to_csv(results_dir / "summary.csv", index=False)
    logger.info("wrote analysis summary for %d board(s) to %s", len(targets), results_dir / "summary.csv")
    return summary_df
