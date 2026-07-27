# EH-CLAP v3 — Fog Node Software & Hardware-Free Testbed

Laptop-side fog node software for **EH-CLAP v3** (Energy Harvesting Cross-Layer
Authentication Protocol). The embedded firmware exists separately and will
eventually talk to this software over LoRa/serial; until hardware is
available, everything here runs against two hardware-free traffic sources
that produce the same wire format:

- `fog.simulator` — one paced stream feeding the live pipeline
  (`fog run`/`fog simulate`), including labeled attack traffic (replay,
  forged tag, corrupted CRC, stale timestamp) for evaluating detection
  accuracy.
- `fog.testbed` (**Phase C**) — a full multi-node network emulator: up to
  100 independently scheduled virtual nodes, a configurable lossy/jittery
  channel, ten packet kinds, ten scripted attack/stress scenarios, and an
  automatically generated CSV/Markdown/LaTeX/PNG/Excel/PDF report for every
  run. See [`fog/testbed/README.md`](fog/testbed/README.md) and
  [`fog/docs/simulation_guide.md`](fog/docs/simulation_guide.md).

This repository also contains **`puf_simulation`** (**Phase D**) — the
device-side counterpart: a hardware-free SRAM Physical Unclonable Function
simulation and validation framework reproducing the ESP32 firmware's
enrollment/reconstruction/key-derivation algorithms against a configurable
synthetic SRAM startup model. See
[`puf_simulation/README.md`](puf_simulation/README.md).

This repository also contains **`rf_pipeline`** (**Phase F**) — the
RTL-SDR RF fingerprinting counterpart: a hardware-free framework covering
IQ ingestion, preprocessing, synchronization, time-frequency transforms,
feature extraction, CNN training/inference, evaluation, analytics,
visualization, and reporting, built against a configurable synthetic
multi-device IQ generator so it works today and needs only a data-source
swap once RTL-SDR hardware is available. See
[`rf_pipeline/README.md`](rf_pipeline/README.md).

This repository also contains **`experiment3`** (**Phase G**) — the CNN
training/evaluation framework that classifies which physical Heltec LoRa
node transmitted a packet, built on top of the real captured-IQ spectrograms
produced by `ehclap_rf_original/rf_preprocess.py` (Phase F). Covers dataset
loading, the CNN architecture, training with early stopping and TensorBoard
logging, inference, evaluation (confusion matrix/ROC/F1), RF confidence
scoring, and visualization (loss curves, t-SNE). See
[`experiment3/README.md`](experiment3/README.md).

This repository also contains **`authentication`/`receiver`/`dashboard`**
(**Phase H**) — the live integration layer that fuses everything above into
one real-time system: every received LoRa packet is authenticated using
both protocol information (`fog.auth`/`fog.replay`, Phases A-C, unmodified)
and RF physical-layer identity (the Phase G CNN run against a live/simulated
IQ capture), plus live energy context, producing one accept/reject decision
per packet, logged to CSV with a full latency breakdown and a live Streamlit
dashboard. See [`authentication/README.md`](authentication/README.md).

## Architecture

```
Packet Source (simulation | binary file | json | csv | serial | replay)
        |
Packet Receiver / Parser  (auto-detects binary/JSON/CSV, typed errors)
        |
Authentication Engine     (state machine: integrity -> timestamp -> nonce ->
        |                  sequence -> tag)
Replay Protection         (sliding window + nonce cache + sequence cache)
        |
Packet Processor          (orchestrates every stage below, no duplicated logic)
        |
Statistics -> Database -> ACK generation -> Structured Logging -> Dashboard
```

Every stage above the transport is written against `fog.io.base.PacketSource`
and `fog.io.base.RawFrame`. **Moving from simulation to real LoRa hardware
requires changing only `fog/config/config.yaml`'s `source:` block** — set
`source.type: serial` and `source.params.port`, and `SerialPacketSource`
(`fog/io/serial_source.py`) takes over with zero other code changes.

See [`fog/docs/architecture.md`](fog/docs/architecture.md) for the full wire
format, pipeline walkthrough, and the hardware cut-over checklist.

`fog.testbed` (Phase C) sits alongside this pipeline as a second,
network-level simulation layer — many independently scheduled nodes plus a
channel model, still funneling every delivered frame through the exact same
`PacketProcessor` above (no authentication/replay logic is duplicated). See
[`fog/docs/simulation_guide.md`](fog/docs/simulation_guide.md).

## Layout

| Directory | Responsibility |
|---|---|
| [`fog/protocol/`](fog/protocol/README.md) | Wire-format packet model, CRC, enums, ACK generation |
| [`fog/config/`](fog/config/README.md) | Pydantic schemas + YAML for every tunable |
| [`fog/io/`](fog/io/README.md) | `PacketSource` abstraction + 6 implementations |
| [`fog/parser/`](fog/parser/README.md) | Binary/JSON/CSV decoding, format auto-detect, typed errors |
| [`fog/auth/`](fog/auth/README.md) | Authentication state machine, key material |
| [`fog/replay/`](fog/replay/README.md) | Sliding window, nonce cache, sequence cache |
| [`fog/simulator/`](fog/simulator/README.md) | Hardware-free, labeled synthetic traffic (single stream) |
| [`fog/testbed/`](fog/testbed/README.md) | **Phase C** — multi-node network emulator: nodes, channel model, ten packet kinds, ten scenarios, analytics, auto-reports |
| [`fog/core/`](fog/core/README.md) | `PacketProcessor` pipeline + stack bootstrap |
| [`fog/database/`](fog/database/README.md) | SQLite persistence + CSV/JSON export (`testbed_repository.py`/`migrations/` add the testbed's tables) |
| [`fog/logger/`](fog/logger/README.md) | Structured console/text/JSON/CSV logging |
| [`fog/analytics/`](fog/analytics/README.md) | pandas-based statistics + detection-accuracy metrics |
| [`fog/visualization/`](fog/visualization/README.md) | matplotlib chart helpers |
| [`fog/dashboard/`](fog/dashboard/README.md) | Streamlit live dashboard (Live Pipeline + Testbed Runs tabs) |
| [`fog/app/`](fog/app/README.md) | Typer CLI (`fog run`, `fog simulate`, `fog stats`, `fog testbed run`, ...) |
| [`fog/scripts/`](fog/scripts/README.md) | Standalone example scripts |
| [`fog/tests/`](fog/tests/README.md) | pytest suite covering every module above |
| [`fog/docs/`](fog/docs/README.md) | Architecture/simulation/developer/user/configuration guides + Sphinx API reference |
| [`authentication/`](authentication/README.md) | **Phase H** — RF-aware authentication fusion: RF authenticator, energy monitor, authentication engine, replay detector, decision logger, statistics |
| [`receiver/`](authentication/README.md) | **Phase H** — `LiveReceiver` (wires `fog`'s pipeline + the RF/energy fusion layer) and the `ehclap-auth` CLI |
| [`dashboard/`](authentication/README.md) | **Phase H** — standalone Streamlit dashboard over the Phase H decision log |
| [`configs/`](authentication/README.md) | **Phase H** — `authentication.yaml`, validated by `authentication/config.py` |

## Quickstart

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# Run a 30s simulated session (5 nodes, mixed normal + attack traffic)
.venv/bin/python -m fog.app.cli simulate --duration-s 30

# Inspect what happened
.venv/bin/python -m fog.app.cli stats

# Render charts to fog/data/plots/*.png
.venv/bin/python -m fog.app.cli plots

# Live dashboard (Streamlit) -- Live Pipeline tab + Testbed Runs tab
.venv/bin/python -m fog.app.cli dashboard
```

Phase C testbed — multi-node scenarios with auto-generated reports:

```bash
# What's available
.venv/bin/python -m fog.app.cli testbed list-scenarios

# Run one: 10 nodes, 5 simulated minutes, reproducible seed
.venv/bin/python -m fog.app.cli testbed run replay_attack --nodes 10 --duration 5m --seed 42

# Every past run, and regenerating a report without re-simulating
.venv/bin/python -m fog.app.cli testbed runs
.venv/bin/python -m fog.app.cli testbed report <run_id> --formats pdf
```

Each `testbed run` writes CSV, Markdown, LaTeX tables, PNG charts, an Excel
workbook, and a PDF summary to `fog/data/testbed_runs/<run_id>/` — see
[`fog/docs/user_guide.md`](fog/docs/user_guide.md) and
[`fog/docs/simulation_guide.md`](fog/docs/simulation_guide.md).

Phase H — live RF-aware authentication, fusing `fog`'s protocol pipeline
with the Phase G CNN:

```bash
.venv/bin/pip install -e ".[authentication]"

# Drive the pipeline (fog's config.yaml + configs/authentication.yaml)
.venv/bin/python -m receiver.cli run --max-packets 100

# Summary + per-device stats, and the live dashboard
.venv/bin/python -m receiver.cli stats
.venv/bin/python -m receiver.cli dashboard
```

See [`authentication/README.md`](authentication/README.md) for the full
architecture, authentication sequence, configuration reference, and
troubleshooting guide.

> On some Python builds, `pip install -e .` registers a `fog` console script
> that isn't picked up correctly (a known editable-install/site.py quirk on
> very new interpreters). `python -m fog.app.cli ...` always works and is
> the form used throughout this README.

Run the test suite:

```bash
.venv/bin/python -m pytest fog/tests -q
# with coverage
.venv/bin/python -m pytest fog/tests -q --cov=fog --cov-report=term-missing
```

The `fog.testbed` package itself is at ~99–100% line coverage; see
[`fog/docs/developer_guide.md`](fog/docs/developer_guide.md) for the test
layout and conventions.

`puf_simulation` (Phase D) has its own test suite, at ~97% line coverage:

```bash
.venv/bin/python -m pytest puf_simulation/tests -q
.venv/bin/python -m pytest puf_simulation/tests -q --cov=puf_simulation --cov-report=term-missing
```

`rf_pipeline` (Phase F) has its own test suite too, at ~96% line coverage,
including a full CLI workflow test:

```bash
.venv/bin/python -m pytest rf_pipeline/tests -q
.venv/bin/python -m pytest rf_pipeline/tests -q --cov=rf_pipeline --cov-report=term-missing
```

`experiment3` (Phase G) has its own test suite, run against a synthetic
mini dataset so it never depends on or modifies the real captures:

```bash
.venv/bin/python -m pytest experiment3/tests -q
.venv/bin/python -m pytest experiment3/tests -q --cov=experiment3 --cov-report=term-missing
```

`authentication`/`receiver`/`dashboard` (Phase H) have their own test suite
too, covering every fusion-layer module plus integration tests against
`fog`'s simulator and a synthetic/replayed RF capture:

```bash
.venv/bin/python -m pytest tests -q
.venv/bin/python -m pytest tests -q --cov=authentication --cov=receiver --cov=dashboard --cov-report=term-missing
```

All suites also run together via `pytest -q` (all are registered in
`pyproject.toml`'s `testpaths`).

## Configuration

Nothing is hardcoded. Six YAML files under [`fog/config/`](fog/config/)
drive the whole system: `config.yaml` (source selection + app identity),
`simulation.yaml`, `authentication.yaml` (including replay-cache sizing),
`database.yaml`, `logging.yaml`, and `testbed.yaml` (the Phase C multi-node
testbed: node count, channel model, packet-kind mix, energy model, report
formats). All are validated by pydantic models in `fog/config/schema.py` —
see [`fog/docs/configuration_guide.md`](fog/docs/configuration_guide.md)
for every field.

Phase H's [`configs/authentication.yaml`](configs/authentication.yaml) is a
separate top-level config (validated by `authentication/config.py`) for the
RF-authentication fusion layer — confidence thresholds per mode, the CNN
checkpoint path, RF/energy source selection, and replay-detector sizing.
See [`authentication/README.md`](authentication/README.md#configuration-guide-configsauthenticationyaml).

## Documentation

| Guide | Covers |
|---|---|
| [`fog/docs/architecture.md`](fog/docs/architecture.md) | Pipeline walkthrough, wire format, hardware cut-over checklist |
| [`fog/docs/simulation_guide.md`](fog/docs/simulation_guide.md) | The Phase C testbed: virtual time, the ten scenarios, extending it |
| [`fog/docs/developer_guide.md`](fog/docs/developer_guide.md) | Setup, testing, lint/format, Sphinx build, extension conventions |
| [`fog/docs/user_guide.md`](fog/docs/user_guide.md) | Every CLI command and the dashboard, end to end |
| [`fog/docs/configuration_guide.md`](fog/docs/configuration_guide.md) | Every field in every one of the six YAML config files |
| [`fog/docs/api_documentation.md`](fog/docs/api_documentation.md) | Module index + how to build the full Sphinx API reference |

Build the generated API reference (Sphinx, `autodoc` + Google-style
docstrings via `napoleon`):

```bash
.venv/bin/pip install -e ".[docs]"
.venv/bin/sphinx-build -b html fog/docs/sphinx fog/docs/sphinx/_build/html
open fog/docs/sphinx/_build/html/index.html
```
