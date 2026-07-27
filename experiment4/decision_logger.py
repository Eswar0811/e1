"""CSV logging of every Experiment 4 packet outcome -- ``experiment4_results.csv``.

One row per packet: identity, telemetry, mode, latency/energy, and the
fog's accept/reject decision. Mirrors
``authentication/decision_logger.py``'s DictWriter-per-row convention.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import TextIO

from experiment4.models import RESULT_CSV_FIELDS, PacketOutcome


class ResultsLogger:
    """Appends one CSV row per :class:`~experiment4.models.PacketOutcome`;
    writes the header once per file."""

    def __init__(self, csv_path: str | Path) -> None:
        self.path = Path(csv_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not self.path.exists() or self.path.stat().st_size == 0
        self._file: TextIO = self.path.open("a", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=RESULT_CSV_FIELDS)
        if is_new:
            self._writer.writeheader()
            self._file.flush()

    def log(self, outcome: PacketOutcome) -> None:
        self._writer.writerow(outcome.to_row())
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> ResultsLogger:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
