# experiment2 -- Per-Primitive Energy Measurement

Part of **EH-CLAP v3**. Benchmarks the energy consumption of the three
authentication primitives used elsewhere in this repo:

- **SRAM-PUF Read** -- delegates to the existing `puf_simulation` engine (Phase D)
- **ASCON-128 Encrypt+Tag** -- delegates to the `ascon` PyPI reference implementation
- **ECDH-P256 Key Agreement** -- delegates to `cryptography`'s OpenSSL-backed EC

For each primitive it reports execution time, energy, current, voltage, and
power, with idle-power correction and full descriptive statistics (mean,
median, std dev, min, max, 95% CI). Runs hardware-free today against a
simulated INA219 power trace; flip one config flag later to read a real
INA219 over serial from an ESP32 rig -- nothing downstream of
`experiment2.logger.INA219Logger` needs to change.

This package only *calls* the primitives above -- it does not implement
`puf_simulation`, `ascon`, or `cryptography` itself, and it never modifies
`fog/`, `authentication/`, `experiment3/`, `rf_pipeline/`, or `receiver/`.

## Architecture

```
INA219Logger / TimingWindow    (experiment2.logger)        <-- swap simulated for real serial data here
        |
PrimitiveBenchmark             (experiment2.benchmarks)      [PUFBenchmark / ASCONBenchmark / ECDHBenchmark / IdleBenchmark]
        |
EnergyIntegrator                (experiment2.energy)          [trapezoidal E = sum P dt]
        |
IdleEnergyCalculator            (experiment2.energy)          [subtracts MCU housekeeping baseline]
        |
Benchmark orchestrator          (experiment2.benchmark)       [warmup -> repetitions -> results/*.csv]
        |
Statistics                      (experiment2.analyzer)        [mean/median/std/min/max/95% CI -> summary.csv]
        |
Reports                         (experiment2.report)          [summary.md / .tex / .html]
        |
Plots                           (experiment2.plots)           [energy_bar / energy_boxplot / current_vs_time / power_vs_time]
        |
CLI                              (experiment2.cli)             [`ehclap-energy` Typer app]
```

Every stage operates on the plain-data types in `experiment2.models`
(`EnergySample` -> `IterationRecord` -> `DescriptiveStats` /
`PrimitiveSummary`). **`EnergySample` is the seam**: `INA219Logger` is the
only place that fabricates one from a simulated model (today) or a serial
read (once real hardware is wired up); every stage downstream just
consumes the type. See [Migrating to real hardware](#migrating-to-real-hardware).

| File | Responsibility |
|---|---|
| `config.py` | Pydantic schema + loader for `configs/experiment2.yaml` |
| `models.py` | Shared data models (`EnergySample`, `IterationRecord`, `DescriptiveStats`, `PrimitiveSummary`) |
| `logger.py` | `TimingWindow` (software timer / GPIO stub) + `INA219Logger` (simulated / serial) + `ResultsWriter` (CSV) |
| `energy.py` | `EnergyIntegrator` (trapezoidal integration) + `IdleEnergyCalculator` (baseline subtraction) |
| `benchmarks.py` | `PrimitiveBenchmark` base class + `PUFBenchmark` / `ASCONBenchmark` / `ECDHBenchmark` / `IdleBenchmark` |
| `benchmark.py` | Orchestrator: warmup, timed repetitions, idle correction, CSV output |
| `analyzer.py` | Descriptive statistics (mean/median/std/min/max/95% CI) -> `summary.csv` |
| `report.py` | `summary.md` / `summary.tex` / `summary.html` generation |
| `plots.py` | `energy_bar.png` / `energy_boxplot.png` / `current_vs_time.png` / `power_vs_time.png` (matplotlib only) |
| `cli.py` | The `ehclap-energy` Typer CLI |
| `utils.py` | Logging setup, reproducible seeding |
| `tests/` | pytest suite for the integrator, statistics, CSV logger, and analyzer |

## Installation

From the repository root (this package shares `eh-clap-fog`'s virtualenv
and `pyproject.toml`):

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# Optional: real crypto backends for ASCONBenchmark/ECDHBenchmark.
# Simulation-mode benchmarking works without these -- see "Optional
# cryptography backends" below.
.venv/bin/pip install -e ".[experiment2]"
```

## Usage

```bash
# One primitive at a time -- writes results/idle.csv + results/<primitive>.csv
.venv/bin/ehclap-energy benchmark --primitive puf
.venv/bin/ehclap-energy benchmark --primitive ascon
.venv/bin/ehclap-energy benchmark --primitive ecdh

# Idle baseline + all three primitives in one run
.venv/bin/ehclap-energy benchmark --all

# Descriptive statistics -> results/summary.csv
.venv/bin/ehclap-energy analyze

# summary.md / summary.tex / summary.html
.venv/bin/ehclap-energy report

# energy_bar.png / energy_boxplot.png / current_vs_time.png / power_vs_time.png
.venv/bin/ehclap-energy plots
```

(Or `python -m experiment2.cli <command>` if the console script doesn't
pick up for your interpreter -- see the root README's note on this.)

## Simulation mode (default)

`configs/experiment2.yaml`'s `simulation.enabled: true` is the default and
requires no hardware. `INA219Logger` fabricates a voltage/current/power
trace per primitive from `SimulationConfig`'s per-primitive nominal
currents (`puf_current_a` < `ascon_current_a` < `ecdh_current_a`, mirroring
the relative cost the real primitives are expected to have), and
`SoftwareTimingWindow` uses `time.perf_counter()` for real (not simulated)
wall-clock timing of the actual primitive call -- so the *time* axis is
always real, even when the *power* axis is simulated. That also means
relative durations reflect *this host's* CPU/OpenSSL performance, not an
embedded MCU's cycle count -- e.g. ECDH-P256 can time faster here than
ASCON-128 because `cryptography`'s EC exchange is native OpenSSL while the
`ascon` package is a pure-Python reference implementation. Only real
ESP32 + INA219 measurements (see below) give firmware-realistic numbers;
the simulation's job is to validate the pipeline end to end, not to
predict absolute embedded energy figures.

### Optional cryptography backends

`PUFBenchmark` always calls the real `puf_simulation` engine already in
this repo. `ASCONBenchmark` and `ECDHBenchmark` call well-vetted external
libraries instead of reimplementing any cryptography:

| Primitive | Backend | Install |
|---|---|---|
| ASCON-128 Encrypt+Tag | [`ascon`](https://pypi.org/project/ascon/) (pure-Python reference implementation) | `pip install ascon` |
| ECDH-P256 Key Agreement | [`cryptography`](https://pypi.org/project/cryptography/) (pyca/cryptography, OpenSSL-backed) | `pip install cryptography` |

If a dependency isn't installed, that benchmark's `run()` raises a
documented `NotImplementedError` (see `_ASCON_INSTALL_HINT` /
`_ECDH_INSTALL_HINT` in `benchmarks.py`) -- exactly the "stub until the
driver/dependency is installed" convention already used by
`authentication.energy_monitor.INA219EnergyMonitor` and
`rf_pipeline.io.rtlsdr_source.RTLSDRIQSource` elsewhere in this repo.

## Firmware

[`firmware/experiment2_sender.ino`](firmware/experiment2_sender.ino) is a
starting-point ESP32 sketch that runs one primitive per build (set
`EXP2_PRIMITIVE`), toggles `GPIO_TIMING_PIN` around every timed operation,
reads the INA219 once per iteration, and streams `CSV,timestamp,primitive,
iteration,voltage,current,power,energy,duration` lines over Serial in
exactly the column order `experiment2.models.FIELDS` expects. It's adapted
from [`firmware/sender_node02.ino`](../firmware/sender_node02.ino) (the
unrelated Experiment 5 voltage-vs-auth-mode LoRa sender this repo already
had) with the LoRa transmission removed and replaced by the primitive
timing loop. SRAM-PUF read uses a real `.noinit`-section trick; ECDH-P256
calls the ESP32 Arduino core's bundled mbedTLS (never reimplemented); the
ASCON-128 path is a documented no-op stub until the
[ascon-c](https://github.com/ascon/ascon-c) reference implementation is
vendored in, mirroring `ASCONBenchmark`'s host-side stub. **Not compiled or
flashed against real hardware in this environment** (no Arduino toolchain
available here) -- verify it on your bench before trusting its numbers,
and see the in-file comment about mbedTLS's legacy-vs-opaque ECDH context
if it doesn't compile against your installed core version.

## Migrating to real hardware

When an ESP32 + INA219 rig becomes available, the **only** things that change:

1. **Power samples**: set `simulation.enabled: false` and `serial.port` /
   `serial.baudrate` in `configs/experiment2.yaml`. `INA219Logger` then
   parses `<voltage>,<current>[,<timestamp>]` lines from the serial stream
   instead of fabricating them -- `experiment2.energy`,
   `experiment2.benchmarks`, `experiment2.analyzer`,
   `experiment2.report`, and `experiment2.plots` are unchanged.
2. **Timing window**: set `timing.backend: gpio` and implement
   `GPIOTimingWindow.begin()`/`end()` (currently a documented stub) to
   toggle `timing.gpio.pin` HIGH/LOW around the operation, so the INA219
   host (or a logic analyzer) can align its trace to the exact window.
3. **Primitive execution**: if the real firmware exposes its primitives
   over serial/RPC instead of running them in-process, replace each
   `PrimitiveBenchmark._operation()` body accordingly -- `warmup()`,
   `run()`, `cleanup()`, and every stage downstream of
   `IterationRecord` are unaffected.

No changes are required to the idle-correction logic, statistics engine,
report generator, plotting code, or CLI.

## Output files

```
experiment2/results/
    idle.csv        # idle-loop baseline trace
    puf.csv         # per-iteration: timestamp, primitive, iteration, voltage, current, power, energy, duration
    ascon.csv
    ecdh.csv
    summary.csv     # per-primitive mean/median/std/min/max/95% CI
    summary.md
    summary.tex
    summary.html
    plots/
        energy_bar.png
        energy_boxplot.png
        current_vs_time.png
        power_vs_time.png
```

## Testing

```bash
.venv/bin/python -m pytest experiment2/tests -q
.venv/bin/python -m pytest experiment2/tests -q --cov=experiment2 --cov-report=term-missing
```
