from __future__ import annotations

from experiment4.crypto.provisioning_export import render_c_header


def test_header_contains_expected_declarations(provisioned_device):
    header = render_c_header(provisioned_device, hkdf_info="exp4-test")

    assert "#define EXP4_NODE_ID 1" in header
    assert '#define EXP4_HKDF_INFO "exp4-test"' in header
    assert "exp4_puf_positions[" in header
    assert "exp4_puf_helper_bits[" in header
    assert "exp4_puf_secret_checksum[32]" in header
    assert "exp4_puf_helper" in header


def test_array_lengths_match_codeword_length(provisioned_device):
    header = render_c_header(provisioned_device, hkdf_info="exp4-test")
    codeword_len = provisioned_device.helper.codeword_length_bits
    assert f"exp4_puf_positions[{codeword_len}]" in header
    assert f"exp4_puf_helper_bits[{codeword_len}]" in header


def test_no_secret_material_present(provisioned_device):
    header = render_c_header(provisioned_device, hkdf_info="exp4-test")
    # The derived device key itself must never appear in provisioning output.
    assert provisioned_device.device_key.key_bytes.hex() not in header.replace(" ", "").replace("0x", "")
