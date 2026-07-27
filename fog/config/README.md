# fog/config

Every tunable in the system lives here — nothing is hardcoded elsewhere.

- `schema.py` — pydantic models (`extra="forbid"`, so typos in YAML fail loudly):
  `AppConfig`, `SimulationConfig`, `AuthConfig` (incl. nested
  `ReplayProtectionConfig`), `DatabaseConfig`, `LoggingConfig`
- `loader.py` — `load_full_config()` reads `config.yaml` and every file it
  references, relative to the project root, and returns a validated `FogConfig`
- `config.yaml`, `simulation.yaml`, `authentication.yaml`, `database.yaml`,
  `logging.yaml` — the actual runtime configuration

**Moving from simulation to real hardware is a one-file edit**: change
`config.yaml`'s `source.type` to `serial` and fill in `source.params`. See
`fog/io/README.md` for what each source type expects in `params`.

## Example

```python
from fog.config.loader import load_full_config

cfg = load_full_config()   # fog/config/config.yaml + everything it references
print(cfg.app.source.type, cfg.simulation.num_nodes, cfg.database.path)

# Or load an alternate config.yaml (e.g. for a different experiment):
cfg2 = load_full_config(Path("fog/config/config.replay_experiment.yaml"))
```

## Tests

`fog/tests/test_config.py`
