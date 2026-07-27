from __future__ import annotations

import numpy as np
import pytest

from puf_simulation.helper_data import export as hd_export
from puf_simulation.helper_data.ecc import create_ecc
from puf_simulation.helper_data.generator import HelperDataGenerator


@pytest.fixture
def helper(enrollment_result, ecc_config):
    ecc = create_ecc(ecc_config)
    result, _secret = HelperDataGenerator(ecc).generate(enrollment_result, np.random.default_rng(3))
    return result


def test_binary_roundtrip(helper, tmp_path):
    path = hd_export.export_binary(helper, tmp_path / "helper.bin")
    reloaded = hd_export.load_binary(path)
    assert (reloaded.positions == helper.positions).all()
    assert (reloaded.helper_bits == helper.helper_bits).all()
    assert reloaded.secret_checksum == helper.secret_checksum
    assert reloaded.ecc_name == helper.ecc_name
    assert reloaded.metadata.device_id == helper.metadata.device_id


def test_json_roundtrip(helper, tmp_path):
    path = hd_export.export_json(helper, tmp_path / "helper.json")
    reloaded = hd_export.load_json(path)
    assert (reloaded.positions == helper.positions).all()
    assert (reloaded.helper_bits == helper.helper_bits).all()
    assert reloaded.secret_checksum == helper.secret_checksum


def test_c_header_contains_expected_symbols(helper, tmp_path):
    path = hd_export.export_c_header(helper, tmp_path / "helper.h", symbol_prefix="puf")
    text = path.read_text()
    assert "PUF_SECRET_LENGTH_BITS" in text
    assert "puf_helper_positions" in text
    assert "puf_helper_bits" in text
    assert "puf_secret_checksum" in text
    assert "#endif" in text


def test_nvs_image_lists_expected_keys(helper, tmp_path):
    import json

    path = hd_export.export_nvs_image(helper, tmp_path / "helper_nvs.json")
    index = json.loads(path.read_text())
    assert index["namespace"] == hd_export.NVS_NAMESPACE
    assert set(index["keys"].keys()) == {"positions", "helper_bits", "checksum", "meta"}
