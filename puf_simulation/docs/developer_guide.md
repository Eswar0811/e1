# Developer Guide

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

This installs `puf_simulation` (and `fog`) in editable mode from the
repository-root `pyproject.toml`, plus `pytest`, `pytest-cov`, `ruff`,
`black`, and `mypy`.

## Running scripts and modules

Always invoke as a module (`python -m puf_simulation....`), never as a bare
file path. On some very new Python builds, running a script by path doesn't
pick up the editable install's finder correctly (the same known
editable-install/`site.py` quirk documented for `fog/` in the repository
root README) -- `python -m puf_simulation.app.cli ...` and `python -m
puf_simulation.scripts.full_pipeline_demo` always work regardless.

## Testing

```bash
.venv/bin/python -m pytest puf_simulation/tests -q
.venv/bin/python -m pytest puf_simulation/tests -q --cov=puf_simulation --cov-report=term-missing
```

Fixtures live in `tests/conftest.py`: `synthetic_config`,
`enrollment_config`, `ecc_config`, `reconstruction_config`, `crypto_config`
are all sized small (256B memory, 8-12 boots, a short repetition code) so
the suite runs in under two seconds -- don't reach for the production
`config/*.yaml` defaults in a unit test unless you're specifically testing
config loading itself (`test_config.py` does that).

`visualization/plots.py` forces the `Agg` matplotlib backend at import
time, so figure tests (`test_visualization.py`) run headless without a
display, in CI or locally.

## Lint / format / type-check

```bash
.venv/bin/ruff check puf_simulation
.venv/bin/black --check puf_simulation
.venv/bin/mypy puf_simulation   # tool.mypy in pyproject.toml scopes this to puf_simulation
```

## Conventions

- **Config, never hardcoding.** A new tunable is a new field on a
  `_StrictModel` in `config/schema.py` (with `extra="forbid"`, so a YAML
  typo fails loudly) plus a default in the matching YAML file -- see
  `config/README.md`.
- **`SRAMImage` is the seam.** Anything that operates on captured SRAM data
  should take `SRAMImage` (or a `list[SRAMImage]`/bit matrix), never a
  `SRAMGenerator` directly, so it keeps working once real hardware data
  exists. `EnrollmentEngine.enroll_from_images()`/`enroll_from_boots()` vs.
  the generator-specific `enroll()` convenience wrapper is the pattern to
  follow for new stages.
- **RNG streams need distinct `spawn_key`s.** Never seed a new
  `numpy.random.Generator` from a device's seed without checking it can't
  collide with an existing stream for that same seed -- see
  `docs/architecture.md`'s "Reproducibility discipline" section and the
  regression test it references before adding a new per-device RNG use.
- **Never persist secret material by default.** `HelperData`,
  `.npz`/JSON/binary exports, and CLI output should carry checksums/
  fingerprints, not raw secrets/keys, unless a flag makes that
  debug-only opt-in explicit (see `--dump-secret-for-testing`,
  `--export-key`).
- **Adding an ECC backend**: implement `helper_data.ecc.base.ECCCode`
  (`encode`, `decode`, `codeword_length_bits`, `params()`), register it in
  `helper_data.ecc.create_ecc()`, add the name to `config.schema.ECCName`.
  Nothing in `helper_data.generator` or `reconstruction.engine` needs to
  change -- see `helper_data/ecc/README.md`.
- **Adding a figure**: follow the `plot_*(data, path_stem, config) ->
  list[Path]` signature in `visualization/plots.py`, use
  `visualization.palette` for color (never an ad hoc hex or a raw
  matplotlib/seaborn default palette -- see that module's docstring for
  why), and call `save_figure()` to respect `PlotsConfig.formats`/`dpi`.
