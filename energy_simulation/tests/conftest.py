"""Shared fixtures for the energy_simulation test suite."""

from __future__ import annotations

import pytest

from energy_simulation.config.loader import EnergyConfig, load_full_config


@pytest.fixture
def default_config() -> EnergyConfig:
    """The committed default configuration bundle."""
    return load_full_config()


@pytest.fixture
def fast_config(default_config: EnergyConfig) -> EnergyConfig:
    """A short, cheap simulation config for tests (30 min, 60 s steps, 2 nodes)."""
    default_config.simulation = default_config.simulation.model_copy(
        update={"duration_s": 1800.0, "timestep_s": 60.0, "num_nodes": 2}
    )
    return default_config
