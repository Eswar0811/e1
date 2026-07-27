# energy_simulation/tests (Phase E12)

Comprehensive unit + integration tests (~97% coverage, target 95%).

- `conftest.py` -- `default_config` / `fast_config` fixtures.
- One file per subsystem: config, harvesting (+ measured CSV), storage,
  consumption, authentication, optimization, scheduler, node+engine,
  analytics, scenarios, visualization, CLI, core math.

```bash
pytest energy_simulation/tests -q
pytest energy_simulation/tests --cov=energy_simulation --cov-report=term-missing
```
