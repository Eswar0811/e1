# experiment1 -- Real-Hardware SRAM-PUF Characterization

Part of **EH-CLAP v3**. Captures cold-boot SRAM startup images from three
ESP32/Heltec boards over USB serial, enrolls a per-device reference
response via majority voting, generates ECC-based fuzzy-extractor helper
data, reconstructs a device key from fresh noisy captures, and
characterizes intra-device bit error rate (BER) and inter-device Hamming
distance (HD). Runs hardware-free today (`simulation.enabled: true` in
`configs/experiment1.yaml`, reusing `puf_simulation`'s synthetic SRAM
model) and against real boards later with no change to the analysis
pipeline.

This package only *calls into* `puf_simulation` (its synthetic SRAM
generator for simulation mode, and its ECC backends for helper data) -- it
never modifies `fog/`, `authentication/`, `receiver/`, `experiment2/`,
`experiment3/`, or `rf_pipeline/`.

## Architecture

```
SRAMSource (Simulated | Serial)   (experiment1.capture)         <-- swap simulated for real serial captures here
        |
SRAMCapture orchestrator          (experiment1.capture)          [captures_per_board cold boots -> raw/<board>/]
        |
EnrollmentEngine                  (experiment1.enrollment)        [per-bit majority vote -> reference.bin/.csv]
        |
HelperDataGenerator                (experiment1.enrollment)        [code-offset fuzzy extractor; ECC from puf_simulation.helper_data.ecc]
        |
ReconstructionEngine + KeyDerivation (experiment1.reconstruction)   [ECC decode -> recovered secret -> device key]
        |
MetricsEngine                      (experiment1.metrics)           [intra-device BER, inter-device HD, stability]
        |
Analysis orchestration              (experiment1.analysis)          [ties every stage together -> summary.csv]
        |
Reports                             (experiment1.report)            [summary.md / .tex / .html]
        |
Plots                               (experiment1.plots)             [ber_histogram / hd_histogram / boxplot / heatmap / reference_bits]
        |
CLI                                  (experiment1.cli)               [`ehclap-puf` Typer app]
```

Every stage operates on the plain-data types in `experiment1.models`
(`RawCapture` -> `EnrollmentResult` -> `HelperData` -> `ReconstructionResult`
-> `BoardSummary`). **`RawCapture` is the seam**: `experiment1.capture` is
the only place that fabricates one (from a real serial protocol or the
simulator); every stage downstream just consumes the type. See
[Migrating to real hardware](#migrating-to-real-hardware).

| File | Responsibility |
|---|---|
| `config.py` | Pydantic schema + loader for `configs/experiment1.yaml` |
| `models.py` | Shared data models (`RawCapture`, `EnrollmentResult`, `HelperData`, `ReconstructionResult`, `BoardSummary`, ...) |
| `capture.py` | `SRAMSource` (simulated / real serial) + `SRAMCapture` orchestrator -- connect, auto-detect the board, receive/validate/persist each cold-boot dump |
| `enrollment.py` | `EnrollmentEngine` (majority vote) + `HelperDataGenerator` (code-offset fuzzy extractor; ECC backend from `puf_simulation.helper_data.ecc`) |
| `reconstruction.py` | `ReconstructionEngine` (ECC decode + checksum verify) + `KeyDerivation` (configurable hash -> 256-bit key) |
| `metrics.py` | `bit_error_rate`, `normalized_hamming_distance`, `MetricsEngine`, descriptive statistics |
| `analysis.py` | Orchestrates every stage across all boards -> `summary.csv` / `ber_per_capture.csv` / `hd_matrix.csv` |
| `report.py` | `summary.md` / `summary.tex` / `summary.html` generation |
| `plots.py` | `ber_histogram.png` / `hd_histogram.png` / `boxplot.png` / `heatmap.png` / `reference_bits.png` (matplotlib only) |
| `cli.py` | The `ehclap-puf` Typer CLI |
| `utils.py` | Structured logging setup, reproducible seeding |
| `tests/` | pytest suite for metrics, config, models, capture, enrollment, reconstruction, analysis, plots, report, and the CLI -- ~99% line coverage |

## Installation

From the repository root (this package shares `eh-clap-fog`'s virtualenv
and `pyproject.toml`):

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

No extra dependencies are needed for simulation mode. Real hardware
capture needs `pyserial` (already a base dependency of this repo).

## Usage

```bash
# Cold-boot SRAM captures -> raw/<board>/
.venv/bin/ehclap-puf capture --board node01
.venv/bin/ehclap-puf capture --all

# Majority-vote enrollment + ECC helper data -> results/<board>/
.venv/bin/ehclap-puf enroll --all

# ECC reconstruction + key-match check against every fresh capture
.venv/bin/ehclap-puf reconstruct --all

# Cross-board BER / HD / stability analysis -> results/summary.csv
.venv/bin/ehclap-puf analyze

# summary.md / summary.tex / summary.html
.venv/bin/ehclap-puf report

# ber_histogram.png / hd_histogram.png / boxplot.png / heatmap.png / reference_bits.png
.venv/bin/ehclap-puf plots

# Everything above, in order, for every configured board
.venv/bin/ehclap-puf all
```

(Or `python -m experiment1.cli <command>` if the console script doesn't
pick up for your interpreter -- see the root README's note on this.)

## Simulation mode (default)

`configs/experiment1.yaml`'s `simulation.enabled: true` is the default and
requires no hardware. `SimulatedSRAMSource` fabricates cold-boot SRAM
images with `puf_simulation.synthetic.generator.SRAMGenerator` -- the same
physical power-up bias/noise model `puf_simulation` already validates --
deterministically seeded per board so different boards behave like
different physical chips (fixed bias per board, independent noise per
boot). This is not a re-implementation of PUF physics: it's the same
generator, reused.

`SimulatedSRAMSource` requires `bit_length / 8` to be one of
`puf_simulation`'s supported SRAM sizes (256, 512, 1024, 2048, 4096, or
8192 **bytes**) -- the shipped default, `bit_length: 4096` (512 bytes), is
already valid. If you change `bit_length`, keep `bit_length // 8` in that
set or simulation mode will reject the configuration (real hardware mode
has no such restriction).

## ECC backends (helper data)

`configs/experiment1.yaml`'s `ecc.name` selects the fuzzy-extractor's
error-correcting code, delegated entirely to
`puf_simulation.helper_data.ecc` -- never reimplemented here:

| `ecc.name` | Status |
|---|---|
| `repetition` (default) | Real, working encode/decode |
| `bch` | Documented placeholder -- `codeword_length_bits` is sized from a conservative rate so helper data can be planned today, but `encode()`/`decode()` raise `NotImplementedError` until a real BCH backend is wired into `puf_simulation/helper_data/ecc/bch.py` |
| `reed_solomon` | Same placeholder status as `bch`, in `puf_simulation/helper_data/ecc/reed_solomon.py` |

Swapping `ecc.name` requires no code change in `experiment1` -- see
`experiment1.enrollment.build_ecc`.

## Key derivation

`experiment1.reconstruction.KeyDerivation` hashes the **ECC-recovered
secret** (not the raw noisy reference bits) into a fixed-length device
key -- `sha256` by default, or `sha3_256`/`blake2s`, each producing up to
their own digest length (`key_derivation.key_length_bits` must not exceed
that). Hashing the recovered secret rather than the raw reference is what
makes the key reproducible across noisy captures: the whole point of the
code-offset construction is that ECC decode recovers the *same* secret
from any capture within the code's correction radius, even though the raw
reference bits themselves differ capture to capture.

## Metrics

- **Intra-device BER**: fraction of bits in each fresh capture that differ
  from the board's enrolled reference (`experiment1.metrics.bit_error_rate`).
- **Inter-device HD**: normalized Hamming distance between every pair of
  boards' references (`experiment1.metrics.MetricsEngine.inter_device_hd`)
  -- ~0.5 for independent devices, as an ideal PUF should give.
- **Stability**: `1 - mean(BER)` per board, with a Student-t 95% CI
  (`experiment1.metrics.describe`).
- **Key match rate**: fraction of fresh captures whose reconstructed
  device key matched the enrollment-time reference key.

## Output files

```
experiment1/raw/<board>/
    capture_0000.bin, capture_0000.json, ..., captures.csv

experiment1/results/
    <board>/
        reference.bin, reference.csv        # majority-vote reference + per-bit detail
        helper_data.json                    # code-offset fuzzy-extractor helper data
        reference_key.hex                   # enrollment-time device key
        reconstruction.csv                  # per-capture ECC reconstruction + key-match results
    summary.csv          # one row per board: BER, HD, key-match rate, stability
    ber_per_capture.csv  # long-format BER, every capture of every board
    hd_matrix.csv         # pairwise inter-device Hamming distance matrix
    summary.md, summary.tex, summary.html
    plots/
        ber_histogram.png, hd_histogram.png, boxplot.png, heatmap.png, reference_bits.png
```

### Three result sets -- which one to cite

This package now produces three separate result directories that report
different BER figures. They are not competing measurements of the same
thing -- they differ in both data source and methodology -- so pick
whichever matches the claim being made, and say which one in the text:

| Directory | Data source | Methodology | Avg. intra-device BER |
|---|---|---|---|
| `experiment1/results/` | **Simulated** SRAM (`SimulatedSRAMSource`, this package's default pipeline above) | Majority-vote reference + ECC | 5.82% |
| `experiment1/results_exp1/` | **Real hardware** boot logs (`run_exp1_real.py`, same enroll/reconstruct/analyze pipeline as above, real input instead of simulated) | Majority-vote reference + ECC | 3.76% |
| `experiment1/E1_results/` | **Real hardware** boot logs (same logs as `results_exp1/`, via `e1_paper_pipeline.py`) | First captured boot image as reference, no majority vote or ECC correction | 5.42% (see `statistics.txt` for per-board mean/median/std/95% CI) |

Practical guidance:

- **Never cite `experiment1/results/` for a real-hardware claim** -- it's
  synthetic data from the default simulation pipeline, kept around for
  testing the software, not for reporting device behavior.
- **`experiment1/E1_results/`'s 5.4168% is the canonical "raw intra-device
  PUF BER"** for the manuscript -- it matches how PUF papers conventionally
  report BER (before error correction), has per-capture granularity and a
  95% CI, and is already what `e5_integrated/e5_simulation.py` reads
  directly (`E1_results/intra_device_BER.csv`).
- **`experiment1/results_exp1/`'s 3.76% is a different, also-legitimate
  metric**: the *post-correction* effective BER after this pipeline's
  majority-vote reference construction and ECC decode. Report it only as
  "post-correction reliability" or "key-reconstruction BER," not as a
  second raw-BER figure competing with `E1_results/`.

## Firmware

**No hardware "receiver" board is needed.** `firmware/experiment1_sender.ino`
talks to the PC over plain USB serial -- `experiment1.capture.SRAMCapture`
(this package, on the host) *is* the receiver. There's no LoRa and no
second microcontroller in this experiment, unlike `experiment3`'s
RF-fingerprinting sender/RTL-SDR pair.

`firmware/experiment1_sender.ino`:

- Reserves SRAM with `__attribute__((section(".noinit")))` so it is never
  zero-initialized by the startup code -- its contents on a genuine
  **cold boot** (power-on reset) reflect the physical SRAM cells'
  power-up bias.
- Detects reset cause via `esp_reset_reason()` and only captures on
  `ESP_RST_POWERON` -- software resets, watchdog resets, and deep-sleep
  wakes are explicitly ignored (logged and skipped), since only a true
  power-cycle produces a meaningful PUF read.
- Speaks a plain-text protocol over USB serial (`BEGIN_CAPTURE` /
  `DEVICE_ID=...` / ... / `DATA=<hex>` / `CRC32=<hex>` / `END_CAPTURE`),
  parsed by `experiment1.capture.SerialSRAMSource` -- see that class's
  docstring for the exact field list.
- Appends a CRC32 of the raw SRAM bytes to every capture, verified on the
  PC side (`SerialSRAMSource` flags -- but still persists, with a
  warning -- any capture whose CRC32 doesn't match).
- Supports an optional GPIO button (bench/protocol-validation use only):
  pressing it resends the current capture immediately. This is **not** a
  substitute for a real power cycle -- SRAM never actually lost power
  since `setup()` ran, so it resends the same sample, useful only for
  confirming serial framing/CRC/host parsing without waiting for the next
  genuine power-on reset.
- Logs `INFO`/`WARN`/`ERROR` lines only -- no ad hoc `Serial.println`
  chatter -- and reports its firmware version, git hash (if available at
  build time), and build timestamp once at boot.
- Does **not** try to count captures across power cycles on-chip: any
  on-chip counter would live in the same SRAM whose power-up bias is
  being measured, and a genuine power-on reset scrambles that counter
  exactly as unpredictably as the PUF region itself. Every power-on reset
  captures and sends exactly one frame; the host
  (`experiment1.capture.SRAMCapture`) assigns the authoritative sequential
  `capture_index` and decides when `captures_per_board` frames have
  arrived. **The operator must physically power-cycle the board between
  captures** (or wire an external relay/power-switch circuit) -- this is
  not automatable from firmware alone.

### Flashing

1. Open `firmware/experiment1_sender.ino` in the Arduino IDE (or
   `arduino-cli`) with the Heltec/ESP32 board support package installed.
2. Set `BIT_LENGTH` to match `configs/experiment1.yaml`'s `bit_length`
   (default 4096 bits / 512 bytes).
3. Flash one board at a time; each reports its own `DEVICE_ID` (eFuse
   MAC) automatically -- no per-board firmware edits needed.
4. Set `configs/experiment1.yaml`'s `serial.ports.<board>` to that
   board's serial port (e.g. `/dev/ttyUSB0` / `/dev/cu.usbserial-*`), and
   `simulation.enabled: false`.

**Not compiled or flashed against real hardware in this environment** (no
Arduino toolchain available here) -- verify on your bench before trusting
its output, and see the in-file comments about `esp_reset_reason()`
availability across ESP32 Arduino core versions.

## Migrating to real hardware

When ESP32/Heltec boards become available, the **only** things that change:

1. **Capture source**: set `simulation.enabled: false` and
   `serial.ports.<board>` in `configs/experiment1.yaml`. `SRAMCapture`
   then reads real cold-boot dumps via `SerialSRAMSource` instead of
   `SimulatedSRAMSource` -- `experiment1.enrollment`,
   `experiment1.reconstruction`, `experiment1.metrics`,
   `experiment1.analysis`, `experiment1.report`, and `experiment1.plots`
   are unchanged.
2. **ECC backend**: flip `ecc.name` to `bch`/`reed_solomon` once a real
   decoder is wired into `puf_simulation/helper_data/ecc/` -- no change
   needed in this package.
3. **Firmware**: flash `firmware/experiment1_sender.ino` to each board per
   [Flashing](#flashing) above.

No changes are required to the majority-vote enrollment logic, helper-data
construction, reconstruction/key-derivation logic, metrics engine,
reports, plots, or CLI.

## Integration hooks

- **Experiment 5** (future, adaptive-authentication energy work) can
  reuse an enrolled PUF reference without duplicating any of this
  package's logic: load `results/<board>/reference.csv` via
  `EnrollmentEngine.load_reference`, and/or `results/<board>/helper_data.json`
  + `reference_key.hex` via `HelperDataGenerator.load` +
  `bytes.fromhex(...)`, then call `ReconstructionEngine.reconstruct()`
  against a fresh capture exactly as `experiment1.analysis.reconstruct_board`
  does.
- **Experiment 2** can benchmark the real SRAM-PUF read operation (instead
  of, or alongside, `puf_simulation.synthetic.generator.SRAMGenerator`,
  which `experiment2.benchmarks.PUFBenchmark` currently calls) by wrapping
  `experiment1.capture.SRAMSource.read_capture()` the same way
  `PUFBenchmark._operation()` already wraps the simulator -- the timing
  window brackets exactly one `read_capture()` call either way. This repo
  does not wire that up automatically (`experiment2/` is not modified by
  this package), but the seam is a single-method call, not a new
  abstraction.

## Testing

```bash
.venv/bin/python -m pytest experiment1/tests -q
.venv/bin/python -m pytest experiment1/tests -q --cov=experiment1 --cov-report=term-missing
```

~99% line coverage across every module (metrics, config, models, capture
-- both simulated and a mocked real-serial protocol -- enrollment, helper
data, reconstruction, key derivation, cross-board analysis, reports,
plots, and the CLI).
