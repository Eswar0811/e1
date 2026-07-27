from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from experiment1.config import Experiment1Config, load_experiment1_config, load_yaml, resolve_path


def test_default_config_file_loads_and_validates() -> None:
    cfg = load_experiment1_config()
    assert cfg.boards
    assert cfg.captures_per_board > 0
    assert cfg.bit_length % 8 == 0
    assert 0.0 < cfg.majority_threshold < 1.0


def test_strict_model_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Experiment1Config.model_validate({"totally_unknown_field": 1})


def test_captures_per_board_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Experiment1Config(captures_per_board=0)


def test_bit_length_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Experiment1Config(bit_length=-1)


def test_majority_threshold_must_be_in_unit_interval() -> None:
    with pytest.raises(ValidationError):
        Experiment1Config(majority_threshold=1.5)


def test_confidence_level_must_be_in_unit_interval() -> None:
    with pytest.raises(ValidationError):
        Experiment1Config(confidence_level=0.0)


def test_boards_must_not_be_empty() -> None:
    with pytest.raises(ValidationError):
        Experiment1Config(boards=[])


def test_load_yaml_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_yaml(tmp_path / "missing.yaml")


def test_load_yaml_rejects_non_mapping(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML mapping"):
        load_yaml(path)


def test_load_experiment1_config_custom_path(tmp_path: Path) -> None:
    path = tmp_path / "experiment1.yaml"
    path.write_text("boards: [alpha, beta]\ncaptures_per_board: 5\n", encoding="utf-8")
    cfg = load_experiment1_config(path)
    assert cfg.boards == ["alpha", "beta"]
    assert cfg.captures_per_board == 5


def test_resolve_path_absolute_passthrough(tmp_path: Path) -> None:
    assert resolve_path(tmp_path) == tmp_path


def test_resolve_path_relative_joins_project_root() -> None:
    resolved = resolve_path(Path("configs/experiment1.yaml"))
    assert resolved.is_absolute()
    assert resolved.name == "experiment1.yaml"
