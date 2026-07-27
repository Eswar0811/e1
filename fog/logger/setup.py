"""Wires up console/text/JSON/CSV logging sinks from ``logging.yaml``."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fog.config.schema import LoggingConfig
from fog.logger.structured import TEXT_FORMAT, CsvFormatter, DefaultFieldsFilter, JsonFormatter

_ROOT_LOGGER_NAME = "fog"
_CSV_HEADER = "timestamp,module,severity,message,packet_id,node_id\n"


def configure_logging(config: LoggingConfig) -> logging.Logger:
    # Attached per-handler (not on the logger) because logger-level filters
    # only run for records logged directly on that logger object — they are
    # skipped for records originating on child loggers like "fog.core.processor"
    # that merely propagate up. Handlers see every record regardless of origin.
    default_fields = DefaultFieldsFilter()

    logger = logging.getLogger(_ROOT_LOGGER_NAME)
    logger.setLevel(config.level.value)
    logger.handlers.clear()
    logger.propagate = False

    if config.console_enabled:
        console = logging.StreamHandler()
        console.addFilter(default_fields)
        console.setFormatter(JsonFormatter() if config.console_json else logging.Formatter(TEXT_FORMAT))
        logger.addHandler(console)

    if config.file_enabled:
        path = Path(config.file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(path, maxBytes=config.max_bytes, backupCount=config.backup_count)
        file_handler.addFilter(default_fields)
        file_handler.setFormatter(logging.Formatter(TEXT_FORMAT))
        logger.addHandler(file_handler)

    if config.json_enabled:
        path = Path(config.json_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        json_handler = RotatingFileHandler(path, maxBytes=config.max_bytes, backupCount=config.backup_count)
        json_handler.addFilter(default_fields)
        json_handler.setFormatter(JsonFormatter())
        logger.addHandler(json_handler)

    if config.csv_enabled:
        path = Path(config.csv_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not path.exists() or path.stat().st_size == 0
        csv_handler = RotatingFileHandler(path, maxBytes=config.max_bytes, backupCount=config.backup_count)
        if is_new:
            with path.open("a", encoding="utf-8") as fh:
                fh.write(_CSV_HEADER)
        csv_handler.addFilter(default_fields)
        csv_handler.setFormatter(CsvFormatter())
        logger.addHandler(csv_handler)

    return logger


def get_logger(name: str) -> logging.Logger:
    """Child logger under the ``fog`` namespace, e.g. ``fog.core.processor``."""
    return logging.getLogger(f"{_ROOT_LOGGER_NAME}.{name}")
