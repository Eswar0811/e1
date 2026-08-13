# experiment5 -- Anchor Stability vs Supply Voltage

Part of **EH-CLAP v3**. Studies how the authentication anchor -- the
combination of SRAM-PUF response and RF fingerprint confidence -- degrades
as supply voltage drops, and derives the adaptive-authentication
thresholds (`FULL`/`NORMAL`/`LIGHT`) an energy-aware deployment would
switch between.

This package **never reimplements PUF bit-error-rate or CNN inference**:
it calls straight into `experiment1` (SRAM-PUF enrollment/reconstruction/
BER) and `experiment3` (the trained RF-fingerprint CNN's confidence) for
those, and adds only what's specific to Experiment 5 -- the voltage
sweep, statistical threshold derivation, and the adaptive decision
policy. `fog/`, `authentication/`, `receiver/`, `experiment1/`,
`experiment2/`, `experiment3/`, and `rf_pipeline/` are never modified.

## Architecture

```
VoltageSource (Simulated | Serial)   (experiment5.capture)          <-- swap simulated for real serial telemetry here
        |
VoltageCapture orchestrator          (experiment5.capture)           [captures_per_voltage readings/voltage -> results/raw/<label>.csv]
        |
PUFAnalyzer  --------------------->  experiment1.capture / .enrollment / .reconstruction / .metrics   [BER, key match -- real, never reimplemented]
RFAnalyzer   --------------------->  experiment3.infer / .confidence                                   [RF confidence -- real trained CNN, never reimplemented]
        |
run_analysis()                       (experiment5.analyzer)          [combines both -> EnrichedRecord rows]
        |
ThresholdEngine + VoltageDecisionEngine (experiment5.thresholds)      [derives FULL/NORMAL/LIGHT bars automatically]
        |
Statistics                           (experiment5.statistics)         [descriptive stats + Pearson correlation]
        |
Reports                              (experiment5.report)             [summary.md / .tex / .html]
        |
Plots                                (experiment5.plots)               [6 required figures, matplotlib only]
        |
CLI                                   (experiment5.cli)                [`ehclap-exp5` Typer app]
```

| File | Responsibility |
|---|---|
| `config.py` | Pydantic schema + loader for `configs/experiment5.yaml`; `puf.ecc` reuses `experiment1.config.ECCConfig` directly |
| `models.py` | Shared data models (`VoltageCaptureRecord`, `RFMeasurement`, `PUFMeasurement`, `EnrichedRecord`, `VoltageSummary`, `ThresholdSet`) |
| `capture.py` | `VoltageSource` (simulated / real serial) + `VoltageCapture` orchestrator |
| `analyzer.py` | `PUFAnalyzer` (-> `experiment1`), `RFAnalyzer` (-> `experiment3`), `run_analysis()` (top-level pipeline) |
| `thresholds.py` | `ThresholdEngine` (percentile / Gaussian / MAD) + `VoltageDecisionEngine` (FULL/NORMAL/LIGHT policy) |
| `statistics.py` | Descriptive stats + Pearson correlation (voltage vs RF confidence vs BER) |
| `report.py` | `summary.md` / `summary.tex` / `summary.html` generation |
| `plots.py` | `ber_vs_voltage.png`, `confidence_vs_voltage.png`, `combined_plot.png`, `voltage_histogram.png`, `thresholds.png`, `boxplot.png` |
| `cli.py` | The `ehclap-exp5` Typer CLI |
| `utils.py` | Structured logging setup, reproducible seeding |
| `tests/` | pytest suite -- ~99% line coverage |

## Installation

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pip install -e ".[experiment5]"   # torch/torchvision, for RFAnalyzer -> experiment3's CNN
```

## Usage

```bash
.venv/bin/ehclap-exp5 capture   # voltage-sweep telemetry -> results/raw/<label>.csv
.venv/bin/ehclap-exp5 analyze   # RF confidence + PUF BER + derived thresholds -> results/summary.csv
.venv/bin/ehclap-exp5 report    # summary.md / summary.tex / summary.html
.venv/bin/ehclap-exp5 plots     # the 6 required figures
.venv/bin/ehclap-exp5 all       # everything above, in order
```

## Serial protocol vs. the enriched CSV

**The firmware cannot compute RF confidence or PUF BER** -- it has no CNN
and no host-stored PUF reference. So `firmware/experiment5_sender.ino`'s
serial protocol only ever reports what an INA219 + the board itself can
measure:

```
CSV,<voltage_label>,<timestamp_ms>,<voltage_v>,<current_a>,<power_w>,<energy_j>,<device_id>
```

`experiment5.capture.SerialVoltageSource` parses exactly that, and
`VoltageCapture` persists it verbatim to `results/raw/<label>.csv`.
`experiment5.analyzer.run_analysis()` then **enriches** each row after the
fact: `PUFAnalyzer` supplies BER + key-match, `RFAnalyzer` supplies RF
confidence + predicted node, and `VoltageDecisionEngine` supplies the
final `auth_mode` -- writing the full schema
(`voltage_label, timestamp_ms, voltage_v, current_a, power_w, energy_j,
device_id, rf_confidence, predicted_node, ber, key_match, auth_mode`) to
`results/measurements.csv`. This two-stage design is the only way to
honor "reuse `experiment1`/`experiment3`, never duplicate BER or
inference" -- neither can run on an ESP32.

## Simulation mode

`configs/experiment5.yaml`'s `simulation.enabled` defaults to `false`
(Experiment 5's primary target, like Experiment 1, is real hardware).
Flip it to `true` for a hardware-free demo/test run. In that mode:

- **Voltage/current/power telemetry** (`SimulatedVoltageSource`): a
  supply held near the target voltage with small Gaussian ripple/noise.
- **PUF BER** (`PUFAnalyzer`): enrolls a fresh reference via
  `experiment1.capture.SimulatedSRAMSource` +
  `experiment1.enrollment.EnrollmentEngine` (hardware-free, real code),
  then generates voltage-parameterized fresh captures with the *same*
  underlying `puf_simulation.synthetic.generator.SRAMGenerator` (same
  seed formula `experiment1.capture.SimulatedSRAMSource` uses, so it's
  physically the same simulated chip). **Important subtlety**: the
  `voltages:` list is a *bus/battery* voltage (what an INA219 measures,
  same rail the original Experiment 5 sender's `selectAuthMode` used --
  4-5V, a 1S LiPo range), not the SRAM's own regulated ~3.3V logic rail.
  `puf_simulation`'s voltage-stress model is calibrated around a 3.3V
  SRAM nominal and is **symmetric** in either direction (over-volting
  stresses cells too -- see `puf_simulation.synthetic.noise.voltage_multiplier`).
  Feeding it the raw 4-5V bus voltage directly models the SRAM as
  *over*-volted and produces a nonsensical, non-monotonic BER trend --
  confirmed the hard way while building this package. `PUFConfig.sram_nominal_voltage_v`
  / `sram_voltage_gain` map the bus-voltage sweep onto the SRAM's own
  scale (a simple linear "volts of SRAM stress per volt of bus drop"
  assumption, not a validated LDO dropout model) before calling
  `generate_boot(voltage_v=...)` -- BER then increases with bus-voltage
  drop as expected.
- **RF confidence** (`RFAnalyzer`): runs `experiment3`'s real trained
  checkpoint (`experiment3/runs/checkpoints/best_model.pt`) on real
  spectrograms (`ehclap_rf_original/node1_dataset/spectrograms/`, cycled
  through). The predicted class is fixed from a clean forward pass; the
  reported confidence comes from **temperature-scaling that same real
  forward pass's logits toward uniform** as bus voltage drops
  (`SimulationConfig.rf_noise_gain_per_volt_drop`), a standard, provably
  monotonic technique. Pixel-space Gaussian noise was tried first and
  rejected: this repo's trained checkpoint turned out to be extremely
  saturated (confidence barely moved even at implausibly large noise
  magnitudes -- verified empirically), so noise injected into the image
  produced an unreliable, sometimes non-monotonic trend. Temperature
  scaling operates on the CNN's genuine logits and is guaranteed to move
  confidence toward chance level (`1/num_classes`) as the scale factor
  shrinks -- the classification decision and every conv/pooling/FC layer
  are still the real, unmodified model.

Never mix simulated and real captures in one report: `run_analysis()`
checks every raw CSV's `source` column and raises if a report would
combine both.

## Automatic threshold derivation

`experiment5.thresholds.ThresholdEngine` never hardcodes a bar. Three
configurable methods (`thresholds.method` in `configs/experiment5.yaml`):

| Method | RF / BER bar |
|---|---|
| `percentile` (default) | A configured percentile of the pooled observed distribution (e.g. 5th percentile of confidence, 95th of BER) |
| `gaussian` | `mean -/+ k * std` |
| `mad` | `median -/+ k * median_abs_deviation` (robust to outliers) |

Each method derives **two tiers** -- a stricter "full" bar and a looser
"normal" bar -- feeding `VoltageDecisionEngine`:

```
FULL   : rf_confidence >= rf_threshold_full   AND ber <= ber_threshold_full
NORMAL : rf_confidence >= rf_threshold_normal AND ber <= ber_threshold_normal
LIGHT  : otherwise
```

`ThresholdSet.correction_margin` reports the headroom between the
configured ECC's theoretical bit-error correction limit and the derived
"normal" BER bar (meaningful for the repetition code only -- `nan` for
the BCH/Reed-Solomon placeholders, which have no real `decode()` yet to
reason about). `ThresholdSet.tau_bins` tags each swept voltage with its
resulting mode.

## Output files

```
experiment5/results/
    raw/
        V5.00.csv, V4.80.csv, ...        # raw firmware telemetry, exactly as captured
    measurements.csv                      # long-format, every capture enriched with RF confidence/BER/auth_mode
    summary.csv                           # one row per voltage: BER/RF/voltage stats, key-match rate, auth_mode
    thresholds.json                       # the derived ThresholdSet
    summary.md, summary.tex, summary.html
    plots/
        ber_vs_voltage.png, confidence_vs_voltage.png, combined_plot.png,
        voltage_histogram.png, thresholds.png, boxplot.png
```

## Firmware

[`firmware/experiment5_sender.ino`](../firmware/experiment5_sender.ino) is
a refactor of [`firmware/sender_node02.ino`](../firmware/sender_node02.ino)
-- literally "the existing Experiment 5 sender" this repo already had
(same `EXP5_LABEL`/INA219/`selectAuthMode` voltage-tier logic), per the
brief's "reuse the existing sender, refactor only if needed." Changes:

- **LoRa is now optional** (`#define ENABLE_LORA 1/0`), wrapping every
  `Radio.*` call in `#if ENABLE_LORA` -- the original always transmitted.
- **Structured logging**: ad hoc `Serial.println` chatter replaced with
  `INFO`/`WARN`/`ERROR`-tagged lines, matching `experiment1_sender.ino`'s convention.
- **CSV protocol** matches this package's parser exactly (SI units --
  volts/amps/watts/joules -- rather than the original's mA/mW/µJ, for
  parser simplicity, matching `experiment2_sender.ino`/`experiment1_sender.ino`'s convention).
  It deliberately does **not** send RF confidence, BER, or an auth mode --
  see "Serial protocol vs. the enriched CSV" above.
- **Optional GPIO marker pin**: pulses around each reading for external
  logic-analyzer/scope synchronization, same idea as
  `experiment2_sender.ino`'s `GPIO_TIMING_PIN`.
- **Build info**: firmware version, git hash (if available), build
  timestamp logged once at boot, matching `experiment1_sender.ino`'s convention.
- **Onboard SSD1306 OLED** shows live experiment status (sample count,
  voltage/current/power, mode, run label) -- see the `.ino`'s own header
  comment for why a custom `oledDisplay` instance is needed instead of the
  Heltec library's internal one.

Everything else -- INA219 reads, device ID, the voltage label, the
`selectAuthMode` FULL/NORMAL/LIGHT breakpoints -- is preserved from the
original.

A few bugs from when OLED support was added have since been fixed: a
duplicate `Radio.Init()` call that ran *before* `Mcu.begin()` (and even
when LoRa was disabled); I2C bus setup that depended on init order between
the OLED and the INA219 rather than an explicit `Wire.begin()`; and the
OLED redraw being included inside the timed INA219 sampling window, which
inflated the CSV's `energy_j` field with OLED-render time. See the `.ino`'s
header comment for the full list.

**Not compiled or flashed against real hardware in this environment** (no
Arduino toolchain available here) -- verify on your bench.

## Integration hooks

- **Experiment 1**: `PUFAnalyzer` calls `experiment1.capture.SimulatedSRAMSource`,
  `experiment1.enrollment.EnrollmentEngine`/`HelperDataGenerator`,
  `experiment1.reconstruction.ReconstructionEngine`/`KeyDerivation`, and
  `experiment1.metrics.bit_error_rate` directly -- zero PUF/BER logic is
  reimplemented. Real-hardware mode (`puf.reference_source: experiment1`)
  loads an enrollment already produced by `ehclap-puf enroll --board <name>`;
  per-voltage real re-captures reuse `experiment1.analysis.load_board_captures`
  by treating each swept voltage as its own "board" (e.g.
  `ehclap-puf capture --board <name>_V4.80`), so no new capture machinery
  is needed on that side either.
- **Experiment 3**: `RFAnalyzer` calls `experiment3.infer.load_checkpoint`/
  `preprocess_image` and `experiment3.confidence.rf_confidence` directly
  against the real trained checkpoint -- the CNN architecture, forward
  pass, and C-phi extraction are never reimplemented.
- **Experiment 2**: not used by this package, but `experiment5.thresholds.ThresholdSet`
  and `VoltageSummary` are plain dataclasses a future benchmarking
  experiment could read without any new coupling.

## Testing

```bash
.venv/bin/python -m pytest experiment5/tests -q
.venv/bin/python -m pytest experiment5/tests -q --cov=experiment5 --cov-report=term-missing
```

~99% line coverage across every module (statistics, thresholds, config,
models, the simulated/real-serial capture parser, both analyzers --
including the real `experiment1`/`experiment3` integration paths --
reports, plots, and the CLI).
