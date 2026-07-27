from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from experiment5.config import Experiment5Config, load_experiment5_config, load_yaml, resolve_path


def test_default_config_file_loads_and_validates() -> None:
    cfg = load_experiment5_config()
    assert cfg.voltages
    assert cfg.captures_per_voltage > 0
    assert 0.0 < cfg.confidence_level < 1.0


def test_strict_model_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Experiment5Config.model_validate({"totally_unknown_field": 1})


def test_voltages_must_not_be_empty() -> None:
    with pytest.raises(ValidationError):
        Experiment5Config(voltages=[])


def test_captures_per_voltage_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Experiment5Config(captures_per_voltage=0)


def test_confidence_level_must_be_in_unit_interval() -> None:
    with pytest.raises(ValidationError):
        Experiment5Config(confidence_level=1.5)


def test_reference_source_must_be_valid() -> None:
    from experiment5.config import PUFConfig

    with pytest.raises(ValidationError):
        PUFConfig(reference_source="bogus")


def test_puf_ecc_reuses_experiment1_ecc_config() -> None:
    from experiment1.config import ECCConfig as E1ECCConfig

    cfg = Experiment5Config()
    assert isinstance(cfg.puf.ecc, E1ECCConfig)


def test_load_yaml_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_yaml(tmp_path / "missing.yaml")


def test_load_yaml_rejects_non_mapping(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML mapping"):
        load_yaml(path)


def test_load_experiment5_config_custom_path(tmp_path: Path) -> None:
    path = tmp_path / "experiment5.yaml"
    path.write_text("voltages: [5.0, 4.5]\ncaptures_per_voltage: 3\n", encoding="utf-8")
    cfg = load_experiment5_config(path)
    assert cfg.voltages == [5.0, 4.5]
    assert cfg.captures_per_voltage == 3


def test_resolve_path_absolute_passthrough(tmp_path: Path) -> None:
    assert resolve_path(tmp_path) == tmp_path


def test_resolve_path_relative_joins_project_root() -> None:
    resolved = resolve_path(Path("configs/experiment5.yaml"))
    assert resolved.is_absolute()
    assert resolved.name == "experiment5.yaml"
