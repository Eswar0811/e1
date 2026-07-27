# Developer Guide

## Setting up

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"        # runtime + pytest/pytest-cov
.venv/bin/pip install -e ".[docs]"       # only if you're building the Sphinx API docs
```

## Running the test suite

```bash
.venv/bin/python -m pytest fog/tests -q
.venv/bin/python -m pytest fog/tests -q --cov=fog --cov-report=term-missing
```

`fog/tests/conftest.py` centralizes fixtures. Every fixture that touches the
filesystem uses `tmp_path` (or a `tmp_path`-backed config) instead of the
real `fog/data/`/`fog/config/` — the one deliberate exception is
`test_config.py`'s integration test, which loads the real checked-in
default YAML files on purpose. Testbed tests additionally get `testbed_config`
(a fast, `tmp_path`-isolated `TestbedConfig`) and `fog_config` (a full
`FogConfig` bundling every section) — see `fog/tests/conftest.py`.

**Never run tests that call `fog.visualization.plots` or
`fog.testbed.reports` without a non-interactive matplotlib backend** — both
modules call `matplotlib.use("Agg")` at import time specifically so this
isn't your problem, but if you add a third module that builds figures,
follow the same pattern or a headless test run can hang trying to open a
real GUI window (this bit an early version of `test_visualization.py`
directly).

## Code style / linting

```bash
.venv/bin/pip install ruff black    # not yet a pinned dependency; install ad hoc
.venv/bin/ruff check fog
.venv/bin/black fog
```

Conventions actually enforced by the existing code (follow these even where
no linter config exists yet):

- `from __future__ import annotations` at the top of every module.
- Full type hints on every public function/method signature.
- `@dataclass(slots=True)` for plain data containers; `pydantic` `BaseModel`
  (via the shared `_StrictModel`, `extra="forbid"`) for anything loaded from
  YAML.
- One-line docstrings on every public class/function; longer prose only
  where a hidden constraint or non-obvious tradeoff needs explaining (see
  `fog/testbed/engine.py`'s module docstring for an example of the latter).
- No global mutable state. Every stateful object (repositories, engines,
  caches) is constructed explicitly and passed in (dependency injection) —
  see `fog.core.bootstrap.build_stack` and `fog.testbed.scenarios.
  ScenarioRunner` for the two "wire everything together" entrypoints.

## Building the Sphinx API docs

```bash
.venv/bin/pip install -e ".[docs]"
.venv/bin/sphinx-build -b html fog/docs/sphinx fog/docs/sphinx/_build/html
open fog/docs/sphinx/_build/html/index.html
```

`fog/docs/sphinx/conf.py` uses `autodoc` + `napoleon` (Google-style
docstrings) and `autosummary` to walk every `fog.*` subpackage. Add a new
package to the toctree in `fog/docs/sphinx/index.rst` if you create one —
everything else is picked up automatically from docstrings.

## Extending the codebase

This project has one strict, repeated convention: **every place behavior
can be swapped is exactly one file that branches on a config-driven
`StrEnum`**, backed by a small `ABC`:

| Swap point | File | Enum |
|---|---|---|
| Transport (sim/file/serial/replay) | `fog/io/factory.py::create_packet_source` | `SourceType` |
| Key material (simulated/firmware) | `fog/auth/keystore.py::build_key_store` | `KeyProviderType` |
| Testbed scenario | `fog/testbed/scenarios.py::create_scenario` | `SCENARIO_REGISTRY` (name → `Scenario` subclass) |
| Testbed packet kind | `fog/testbed/packet_types.py::build_strategy_registry` | `PacketKind` |

When adding a new implementation of something (a new transport, a new
scenario, a new report format), find the matching table row first — the
change should be additive to exactly that one file/registry, never scattered
`if`/`elif` chains elsewhere. See `fog/docs/simulation_guide.md` for the
step-by-step for the two testbed rows above.

## Package layout

See the table in the top-level [`README.md`](../../README.md) — every
subpackage under `fog/` has its own `README.md` with a module map and a
runnable example. Start there before reading source.
