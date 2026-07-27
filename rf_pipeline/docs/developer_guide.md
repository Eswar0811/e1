# Developer Guide

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev,rf]"
```

`[dev]` installs `pytest`/`pytest-cov`/`ruff`/`black`/`mypy`. `[rf]`
installs `torch`/`torchvision`/`scikit-learn` — required for
`rf_pipeline.models`/`training`/`inference`/`evaluation`/`visualization`
(everything from `features` down works without it). CPU-only wheels are
plenty for this framework; there's no CUDA requirement anywhere in the code.

## Running scripts and modules

Always invoke as a module (`python -m rf_pipeline....`), never as a bare
file path — same `pip install -e .`/`site.py` quirk on very new Python
builds documented for `fog/`/`puf_simulation/` in the repository-root
README. `python -m rf_pipeline.app.cli ...` and
`python -m rf_pipeline.scripts.full_pipeline_demo` always work regardless
of whether the `rfpipe` console script got registered correctly.

## Testing

```bash
.venv/bin/python -m pytest rf_pipeline/tests -q
.venv/bin/python -m pytest rf_pipeline/tests -q --cov=rf_pipeline --cov-report=term-missing
```

Fixtures live in `tests/conftest.py`: `synthetic_config` (3 devices, 6
bursts each), `feature_config` (1024-sample fixed length), `model_config`,
`training_config` (2 epochs) are all sized small/fast — don't reach for the
production `config/*.yaml` defaults in a unit test unless you're
specifically testing config loading/CLI wiring itself (`test_config.py`,
`test_cli.py` do that with their own tmp-path config trees).

`visualization/plots.py` forces the `Agg` matplotlib backend at import
time, so figure tests (`test_visualization.py`) run headless.

`test_cli.py` drives the full `preprocess -> train -> evaluate -> report ->
infer` workflow through `typer.testing.CliRunner` against a tmp-path config
— that's the fastest way to sanity-check an end-to-end change without
running the real CLI by hand.

## Lint / format / type-check

```bash
.venv/bin/ruff check rf_pipeline
.venv/bin/black --check rf_pipeline
.venv/bin/mypy rf_pipeline   # tool.mypy in pyproject.toml scopes this to rf_pipeline (+ puf_simulation, energy_simulation)
```

## Conventions

- **Config, never hardcoding.** A new tunable is a new field on a
  `_StrictModel` in `config/schema.py` (`extra="forbid"`, so a YAML typo
  fails loudly) plus a default in the matching YAML file — see
  `config/README.md`.
- **`IQRecording` is the seam.** Anything that operates on captured RF data
  should take `IQRecording` (or `list[IQRecording]`), never an `IQSource`
  subclass directly, so it keeps working once real RTL-SDR data exists —
  see `docs/architecture.md`'s "why the pipeline is source-agnostic"
  section.
- **Adding an `IQSource`**: implement `io.base.IQSource`
  (`connect`/`disconnect`/`read`), register it in `io.factory.create_iq_source()`,
  add the type name to `config.schema.IQSourceType`. Nothing downstream of
  `io/` needs to change — see `io/README.md`.
- **Adding a preprocessing/synchronization stage**: write a pure function
  `samples -> samples` (or one that also takes `sample_rate_hz`/
  `center_freq_hz` where the math needs it) in the relevant module, add its
  config section to `PreprocessingConfig`/`SynchronizationConfig`, wire it
  into `PreprocessingPipeline.run()`/`SynchronizationPipeline.extract_bursts()`'s
  stage dispatch. Existing stages are the template.
- **Adding a feature representation**: subclass
  `features.base.FeatureExtractor` (`output_shape` property +
  `extract(recording) -> np.ndarray`), add the name to
  `config.schema.FeatureKind`, register it in
  `features.factory.create_feature_extractor()`. If it's image-shaped, keep
  the `(channels, H, W)` convention (`raw_iq` uses `H=1`) so every
  `rf_pipeline.models` architecture accepts it unchanged.
- **Adding a model architecture**: a `torch.nn.Module` taking
  `(input_channels, num_classes, dropout)` in `models/`, registered in
  `models.factory.create_model()`, name added to
  `config.schema.ModelArchitecture`. Use strided convolutions (not
  `MaxPool2d`) if downsampling a dimension that might be size 1 (e.g.
  `raw_iq`'s height) — see `models/baseline_cnn.py`'s module docstring for
  why `MaxPool2d` can silently collapse a size-1 dimension to zero.
- **Adding a figure**: follow the `plot_*(data, path_stem, config) ->
  list[Path]` signature in `visualization/plots.py`, use
  `visualization.palette` for color (never an ad hoc hex or a raw
  matplotlib/seaborn default palette), and call `save_figure()` to respect
  `PlotsConfig.formats`/`dpi`.
- **`sqlite3.connect(...)` as a context manager commits/rolls back — it does
  not close the connection.** Always pair it with `contextlib.closing()` (or
  an explicit `try/finally: conn.close()`), or you'll leak file handles —
  see `evaluation/db.py` and `analytics/summary.py` for the pattern.
