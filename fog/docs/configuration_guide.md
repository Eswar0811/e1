# Configuration Guide

Nothing in `fog/` is hardcoded — every tunable lives in one of six YAML
files under `fog/config/`, each validated by a `pydantic` model in
`fog/config/schema.py` with `extra="forbid"` (an unrecognized key fails
loudly at startup rather than being silently ignored). `fog.config.loader.
load_full_config()` loads `config.yaml` first, then follows the four (now
five) paths it contains to load and validate the rest into one `FogConfig`.

## `config.yaml` — top-level, wires everything else together

| Key | Meaning |
|---|---|
| `app_name`, `fog_node_id`, `environment` | Identity fields, mostly for logging/ACKs |
| `source.type` | `simulation \| binary_file \| json_file \| csv_file \| serial \| replay` — **the only place transport type is chosen** |
| `source.params` | Type-specific (e.g. `path` for file sources, `port`/`baudrate` for serial) |
| `dashboard.*` | Streamlit defaults: dark mode, refresh interval, max points |
| `*_config_path` | Where to find each of the other five files (relative paths resolve against the repo root) |

**Switching from simulation to real LoRa hardware touches only this file's
`source` block** — see `fog/docs/architecture.md`.

## `simulation.yaml` — the single-stream simulator (`fog.simulator`)

Consulted only when `source.type` is `simulation` or `replay`-of-a-simulated-capture.
Controls `TrafficGenerator`: node count/ID range, packet rate, payload size
range, RSSI/SNR range, and the labeled-attack mix (`attack_probability` plus
`replay_attack_ratio`/`bad_crc_ratio`/`bad_key_ratio`/`stale_timestamp_ratio`).
`seed` makes a run byte-for-byte reproducible.

## `authentication.yaml` — auth engine + replay protection + key material

| Key | Meaning |
|---|---|
| `key_provider` | `simulated` (keys from `simulated_keys` below) or `firmware` (from a JSON file the real hardware's key exchange writes) — **the only place key-source is chosen** |
| `hmac_digest_size`, `auth_timeout_s`, `max_timestamp_drift_s` | Auth engine tuning |
| `simulated_keys` | `{node_id: hex_key}` — used by `fog simulate`/`fog run` when `key_provider: simulated`. **Not** used by the testbed (see below) |
| `replay.*` | `ReplayProtectionConfig`: sliding-window size, nonce/sequence cache sizes and TTL, sweep interval |

## `database.yaml` — the live pipeline's `packets` table

`backend` (sqlite), `path`, `export_dir`, `batch_size`, `retention_days`.
Used by `fog.database.repository.PacketRepository` — the table `fog
run`/`fog simulate`/`fog stats`/`fog plots`/the dashboard's "Live Pipeline"
tab all read and write.

## `logging.yaml` — structured logging sinks

Independently toggleable console (text or JSON), rotating text file,
rotating JSON Lines file, and rotating CSV file, plus `max_bytes`/
`backup_count` for rotation. See `fog/logger/README.md`.

## `testbed.yaml` — the Phase C multi-node testbed (`fog.testbed`)

A separate config section from `simulation.yaml` on purpose: the testbed
models a *network* of independently scheduled nodes plus a channel, not one
paced stream, and it derives its own deterministic per-node keys (see
below) rather than reusing `authentication.yaml`'s `simulated_keys`.

| Key | Meaning |
|---|---|
| `seed` | Seeds node key derivation, channel randomness, and packet-kind selection — a run is fully reproducible given the same seed and the same call sequence |
| `node_count`, `node_id_start` | Default node population (CLI `--nodes` overrides per-run) |
| `packet_rate_hz` | Average packets/sec **per node** (not aggregate, unlike `simulation.yaml`) |
| `max_events` | Safety cap on the discrete-event queue. Every event replays the real HMAC-verify + parse + replay-check pipeline in pure Python, so this is tuned to keep an interactive run inside roughly a minute of wall clock — raise it (or pass `--max-events`) for large `node_count x duration` sweeps you're willing to let run longer. `RunSummary.truncated` reports whether it was hit |
| `channel.*` | `ChannelModelConfig`: `loss_probability`, `delay_ms_min/max`, `jitter_ms`, `corruption_probability`, `duplicate_probability`, `out_of_order_probability`, `noise_floor_db` |
| `packet_mix.*` | `PacketMixConfig`: relative weight per `PacketKind` (normal/corrupted/tampered/replay/delayed/duplicate/oversized/empty/random/malformed); need not sum to 1, normalized at selection time |
| `energy.*` | `EnergyModelConfig`: start range, `tx_cost`, harvest range (defaults average to roughly `tx_cost`, so a node's energy random-walks around equilibrium unless a scenario like `low_energy` deliberately unbalances it), `low_energy_threshold` |
| `report_formats` | Default list for `fog testbed run`'s auto-generated report: any of `csv, markdown, excel, latex, png, pdf` |
| `output_dir` | Where per-run report bundles land: `<output_dir>/<run_id>/` |
| `db_path` | The shared SQLite file (`scenario_runs` + `testbed_events`) `fog testbed runs` lists from — separate from `database.yaml`'s `path`, so testbed runs never mix with live-pipeline data |

**Node keys are deterministic, not configured**: `fog.testbed.factory.
derive_node_key(seed, node_id)` = `sha256(f"testbed:{seed}:{node_id}")[:16]`,
so a run can scale to 100 nodes without 100 manual YAML entries. This is a
different key-material path from `authentication.yaml`'s `simulated_keys` /
`FirmwareKeyProvider` — the testbed always uses simulated (derived) keys,
since it models the network layer, not hardware provisioning.

## Overriding at the CLI

Every `fog testbed run` flag (`--nodes`, `--duration`, `--seed`,
`--max-events`, `--formats`) overrides the corresponding `testbed.yaml`
value for that one run only — the file itself is never mutated. Scenarios
themselves also override specific fields (e.g. `high_traffic` multiplies
`packet_rate_hz` by 5) *before* CLI flags are applied, so an explicit
`--nodes`/`--seed`/`--max-events` always wins over a scenario's own default.
