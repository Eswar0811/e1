# puf_simulation/config

Pydantic schemas (`schema.py`) + YAML loading (`loader.py`) for every
tunable in the framework. Nothing outside this package should hardcode a
parameter -- it should be a field on one of these models, set in one of the
six YAML files here.

| File | Validates |
|---|---|
| `config.yaml` | `AppConfig` -- project identity, seed, output/report dirs, paths to the other five files |
| `synthetic.yaml` | `SyntheticConfig` -- memory size, cell-mix fractions, flip-probability ranges, environment model |
| `enrollment.yaml` | `EnrollmentConfig` -- boot count, device id, reliability thresholds |
| `reconstruction.yaml` | `ReconstructionConfig` -- ECC selection/params, Monte Carlo sweep defaults |
| `crypto.yaml` | `CryptoConfig` -- KDF algorithm, key length, HKDF info string |
| `plots.yaml` | `PlotsConfig` -- DPI, output formats, figure size, palette |

Every model uses `extra="forbid"` (a typo in YAML fails loudly, not
silently) and is validated eagerly on load.

## Example

```python
from puf_simulation.config.loader import load_full_config

cfg = load_full_config()  # puf_simulation/config/config.yaml + everything it references
print(cfg.synthetic.memory_size_bytes, cfg.enrollment.boot_count)
```

Pass a custom `config.yaml` path (e.g. pointing at a different
`synthetic_config_path`) to run an isolated experiment without touching the
defaults: `load_full_config(Path("experiments/high_noise/config.yaml"))`.
