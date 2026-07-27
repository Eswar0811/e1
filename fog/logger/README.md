# fog/logger

Structured logging: console, rotating text file, JSON Lines, and CSV, all
driven by `logging.yaml`. Every record carries timestamp, module, severity,
message, `packet_id`, and `node_id`.

- `setup.py` — `configure_logging(logging_config)` wires up whichever sinks
  are enabled; `get_logger(name)` returns a child of the `fog` logger
  (e.g. `fog.core.processor`).
- `structured.py` — `JsonFormatter`, `CsvFormatter`, and
  `DefaultFieldsFilter` (fills in `packet_id`/`node_id` when a log call
  doesn't pass them via `extra=`).

Filters are attached **per-handler**, not on the logger object — a
logger-level filter only runs for records logged directly on that logger,
never for records that merely propagate up from a child logger like
`fog.core.processor`. Handlers see every record regardless of origin, so
that's where `DefaultFieldsFilter` lives.

## Example

```python
from fog.logger import configure_logging, get_logger

configure_logging(logging_config)          # from logging.yaml
log = get_logger("my.module")
log.info("packet accepted", extra={"packet_id": "abc123", "node_id": 4})
```

## Tests

Exercised indirectly by `fog/tests/test_processor.py` (every processed frame
logs through this module); logging is stdlib-based and deliberately thin.
