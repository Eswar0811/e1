"""Structured formatters/filters shared by every logging sink.

Every emitted record is guaranteed to carry: timestamp, module, severity,
message, packet_id, node_id (Phase B9). Call sites pass ``packet_id`` /
``node_id`` via ``extra=``; the filter below fills in defaults for records
that don't (e.g. startup/shutdown messages).
"""

from __future__ import annotations

import csv
import io
import json
import logging
import time


class DefaultFieldsFilter(logging.Filter):
    """Ensures every record has ``packet_id`` and ``node_id`` attributes."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "packet_id"):
            record.packet_id = ""
        if not hasattr(record, "node_id"):
            record.node_id = ""
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created))
            + f".{int(record.msecs):03d}Z",
            "module": record.name,
            "severity": record.levelname,
            "message": record.getMessage(),
            "packet_id": getattr(record, "packet_id", ""),
            "node_id": getattr(record, "node_id", ""),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


class CsvFormatter(logging.Formatter):
    """Renders one CSV row per record (no header — the handler writes that once)."""

    fields = ("timestamp", "module", "severity", "message", "packet_id", "node_id")

    def format(self, record: logging.LogRecord) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created)),
                record.name,
                record.levelname,
                record.getMessage(),
                getattr(record, "packet_id", ""),
                getattr(record, "node_id", ""),
            ]
        )
        return buf.getvalue().rstrip("\r\n")


TEXT_FORMAT = "%(asctime)s [%(levelname)-8s] %(name)s (packet=%(packet_id)s node=%(node_id)s) %(message)s"
