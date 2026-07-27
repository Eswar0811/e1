# Configuration Guide

Every field, across the six YAML files under `puf_simulation/config/`, all
validated by pydantic models in `config/schema.py` (`extra="forbid"` --
an unknown field fails to load rather than being silently ignored).

## `config.yaml` -> `AppConfig`

| Field | Default | Meaning |
|---|---|---|
| `project_name` | `eh-clap-puf-sim` | Free-text identifier, shown by `show-config` |
| `seed` | `42` | Not consumed directly by the pipeline (each YAML file has its own `seed`) -- a top-level convenience default |
| `output_dir` | `puf_simulation/datasets` | Where `generate`/`enroll` write per-device output |
| `reports_dir` | `puf_simulation/reports` | Where `simulate`/`report` write output |
| `*_config_path` | `puf_simulation/config/*.yaml` | Paths to the other five files -- point these at an alternate set for an isolated experiment |

## `synthetic.yaml` -> `SyntheticConfig` (Phase D1)

| Field | Default | Meaning |
|---|---|---|
| `memory_size_bytes` | `1024` | One of 256/512/1024/2048/4096/8192 |
| `seed` | `42` | Fixes cell fabrication (bias, category, base flip probability) and every boot's RNG stream |
| `bias_range` | `[0.02, 1.0]` | Range of `\|bias\|` magnitude sampled per cell |
| `cell_mix.{stable,weak,unstable}_fraction` | `0.70/0.20/0.10` | Must sum to 1.0; fraction of cells in each intrinsic stability category |
| `flip_probability_ranges.{stable,weak,unstable}` | see file | Nominal (25C/3.3V/0 aging) flip-probability range per category |
| `environment.nominal_temperature_c` / `nominal_voltage_v` | `25.0` / `3.3` | Reference point flip-probability multipliers are computed against |
| `environment.temperature_coefficient` / `voltage_coefficient` | `0.008` / `0.6` | How fast flip probability grows with deviation from nominal |
| `environment.aging_bias_drift_per_kcycle` / `max_aging_bias_bonus` | `0.0025` / `0.15` | NBTI-style aging: cells slowly stabilize, capped |

## `enrollment.yaml` -> `EnrollmentConfig` (Phase D2/D3)

| Field | Default | Meaning |
|---|---|---|
| `boot_count` | `20` | Number of power-up captures averaged during enrollment (>= 3) |
| `device_id` | `sim-device-0001` | Free-text identifier stored in `EnrollmentMetadata` |
| `reliability_thresholds.{highly_reliable,reliable,weak,discard_below}` | `0.98/0.90/0.75/0.60` | The four cut points partitioning `reliability_score` into five `ReliabilityClass` tiers |
| `reliability_mask_threshold` | `0.90` | A cell enters the `reliability_mask` (usable for helper data) iff its score is at least this |

## `reconstruction.yaml` -> `ReconstructionConfig` (Phase D5/D6/D8/D9)

| Field | Default | Meaning |
|---|---|---|
| `ecc.name` | `repetition` | One of `repetition` (implemented), `bch`/`reed_solomon` (placeholder interfaces) |
| `ecc.repetition_factor` | `5` | Repetition code only; must be odd; corrects `(factor-1)//2` errors/block |
| `ecc.secret_length_bits` | `128` | Length of the random secret drawn at helper-data generation |
| `monte_carlo.trials_per_level` | `200` | Trials per noise level in `experiments.monte_carlo` |
| `monte_carlo.noise_levels` | `[0, 0.01, 0.02, 0.05, 0.08, 0.12, 0.2]` | Injected random-flip probabilities swept |
| `monte_carlo.base_seed` | `1000` | Device seed for trial 0; trial `i` uses `base_seed + i` |
| `max_residual_errors_warn` | `2` | A successful reconstruction still logs a warning if the ECC had to correct more than this many bits (close to its correction limit) |

## `crypto.yaml` -> `CryptoConfig` (Phase D7)

| Field | Default | Meaning |
|---|---|---|
| `algorithm` | `hkdf-sha256` | `hkdf-sha256` or `sha256` |
| `key_length_bits` | `256` | One of 128/192/256 |
| `hkdf_info` | `eh-clap-v3-device-key` | HKDF "info" context string (or appended to the SHA-256 fallback's input) -- binds derived keys to this protocol |

## `plots.yaml` -> `PlotsConfig` (Phase D11)

| Field | Default | Meaning |
|---|---|---|
| `dpi` | `300` | Must be >= 300 (publication quality) |
| `formats` | `[png]` | Any of `png`, `svg`, `pdf` |
| `style` | `seaborn-v0_8-whitegrid` | A `matplotlib.style` name; unknown names fall back silently to the framework's own theme |
| `palette` | `deep` | Reserved for future use -- figures always use the validated, colorblind-safe palette in `visualization/palette.py` regardless (see that module's docstring) |
| `figure_width_in` / `figure_height_in` | `8.0` / `5.0` | Figure size in inches |
