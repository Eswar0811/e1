"""CSV logging of every 24h-simulation packet -- ``logs/packet_log.csv``.

Same ``csv.DictWriter``-per-row, header-once convention as
``experiment4.decision_logger.ResultsLogger`` / ``authentication.decision_logger``,
parametrized on :class:`experiment4.sim24h.models.Sim24hPacketRecord`'s wider
row shape instead of :class:`experiment4.models.PacketOutcome`'s.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import TextIO

from experiment4.sim24h.models import SIM24H_CSV_FIELDS, Sim24hPacketRecord


class Sim24hResultsLogger:
    """Appends one CSV row per :class:`Sim24hPacketRecord`; writes the
    header once per file."""

    def __init__(self, csv_path: str | Path) -> None:
        self.path = Path(csv_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not self.path.exists() or self.path.stat().st_size == 0
        self._file: TextIO = self.path.open("a", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=SIM24H_CSV_FIELDS)
        if is_new:
            self._writer.writeheader()
            self._file.flush()

    def log(self, record: Sim24hPacketRecord) -> None:
        self._writer.writerow(record.to_row())
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> Sim24hResultsLogger:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
