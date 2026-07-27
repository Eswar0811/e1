from __future__ import annotations

from pathlib import Path

import pytest

from energy_simulation.config.schema import HarvestingConfig
from energy_simulation.harvesting.models import MeasuredHarvester, create_harvester


@pytest.fixture
def irradiance_csv(tmp_path: Path) -> Path:
    csv = tmp_path / "irr.csv"
    csv.write_text("time_s,irradiance_w_m2\n0,0\n3600,500\n7200,1000\n10800,0\n", encoding="utf-8")
    return csv


def test_measured_harvester_interpolates_csv(irradiance_csv: Path):
    cfg = HarvestingConfig.model_validate({"model": "measured", "irradiance_csv_path": str(irradiance_csv)})
    h = MeasuredHarvester(cfg)
    # Midpoint between 0 and 500 at t=1800 should be ~250.
    assert 200 < h.irradiance_w_m2(1800.0) < 300
    assert h.sample(7200.0, 1.0).irradiance_w_m2 == pytest.approx(1000.0)


def test_measured_harvester_wraps_modulo_span(irradiance_csv: Path):
    cfg = HarvestingConfig.model_validate({"model": "measured", "irradiance_csv_path": str(irradiance_csv)})
    h = MeasuredHarvester(cfg)
    span = 10800.0
    assert h.irradiance_w_m2(3600.0) == pytest.approx(h.irradiance_w_m2(3600.0 + span))


def test_factory_builds_measured(irradiance_csv: Path):
    cfg = HarvestingConfig.model_validate({"model": "measured", "irradiance_csv_path": str(irradiance_csv)})
    assert isinstance(create_harvester(cfg), MeasuredHarvester)


def test_committed_sample_dataset_loads():
    cfg = HarvestingConfig.model_validate(
        {"model": "measured", "irradiance_csv_path": "energy_simulation/datasets/measured_irradiance.csv"}
    )
    h = MeasuredHarvester(cfg)
    # Noon (t=43200) should be well-lit in the committed trace.
    assert h.irradiance_w_m2(43200.0) > 300.0
