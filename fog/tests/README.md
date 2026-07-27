# fog/tests

pytest suite covering every module in `fog/`. Centralized here (rather than
one `tests/` folder per module) so fixtures — an isolated `AuthConfig`,
`DatabaseConfig`, `LoggingConfig`, `SimulationConfig`, a signed test packet
builder — are defined once in `conftest.py` and shared everywhere, instead
of being duplicated per module.

| File | Covers |
|---|---|
| `test_packet.py` | `fog/protocol/packet.py` |
| `test_ack.py` | `fog/protocol/ack.py` |
| `test_config.py` | `fog/config/` |
| `test_sources.py` | `fog/io/` |
| `test_parser.py` | `fog/parser/` |
| `test_auth.py` | `fog/auth/` |
| `test_replay.py` | `fog/replay/` |
| `test_simulator.py` | `fog/simulator/` |
| `test_processor.py` | `fog/core/` |
| `test_database.py` | `fog/database/` |
| `test_statistics.py` | `fog/analytics/` |

All fixtures use `tmp_path` for anything filesystem-related — no test
touches the real `fog/data/` directory or the checked-in `config.yaml`
files (except `test_config.py`'s one deliberate integration test that loads
the real defaults, to guarantee they always stay valid).

## Run

```bash
.venv/bin/python -m pytest fog/tests -q
```
