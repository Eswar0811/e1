"""Experiment 1 -- run the full real-hardware pipeline against the bench
boot logs (``node1_boot.csv`` / ``node2_boot.csv`` / ``node3_boot.csv``).

Ingests each board's serial console dump (`experiment1.boot_log_ingest`)
into ``experiment1/raw_exp1/<board>/`` in the same format a live capture
session would produce, then runs the unmodified enroll -> reconstruct ->
analyze -> report -> plots pipeline (`experiment1.analysis`,
`experiment1.report`, `experiment1.plots`) against
``configs/experiment1_real.yaml``, writing everything to
``experiment1/results_exp1/`` (kept separate from the simulated run's
``experiment1/results/``).

    .venv/bin/python -m experiment1.run_exp1_real
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from experiment1 import analysis, plots, report
from experiment1.boot_log_ingest import parse_boot_log
from experiment1.capture import SRAMCapture
from experiment1.config import load_experiment1_config, resolve_path

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

_CONFIG_PATH = "configs/experiment1_real.yaml"
_BOOT_LOGS = {
    "node01": "experiment1/node1_boot.csv",
    "node02": "experiment1/node2_boot.csv",
    "node03": "experiment1/node3_boot.csv",
}


def ingest_all(config) -> None:
    """Parse every board's boot log and persist it into ``config.output.raw_dir``,
    replacing any previous ingest so reruns are idempotent."""
    orchestrator = SRAMCapture(config)
    raw_root = resolve_path(Path(config.output.raw_dir))
    for board, log_path in _BOOT_LOGS.items():
        board_dir = raw_root / board
        if board_dir.exists():
            shutil.rmtree(board_dir)
        board_dir.mkdir(parents=True, exist_ok=True)

        captures = parse_boot_log(log_path, board)
        bad_crc = sum(not c.metadata.crc32_ok for c in captures)
        if bad_crc:
            logger.warning("%s: %d/%d captures failed CRC32 validation", board, bad_crc, len(captures))
        for capture in captures:
            orchestrator._validate(capture)
            orchestrator._persist(capture, board_dir)
        logger.info("ingested %s: %d cold-boot captures from %s", board, len(captures), log_path)


def main() -> None:
    config = load_experiment1_config(_CONFIG_PATH)

    ingest_all(config)

    for board in config.boards:
        analysis.enroll_board(config, board)
        analysis.reconstruct_board(config, board)

    summary_df = analysis.analyze(config)
    report.generate_reports(config, summary_df)
    written_plots = plots.save_all_plots(config)

    results_dir = resolve_path(Path(config.output.output_dir))
    logger.info("wrote %d plot file(s) under %s", len(written_plots), config.output.plots_dir)
    print(f"\nResults written to {results_dir}\n")
    print(summary_df.to_string(index=False))


if __name__ == "__main__":
    main()
