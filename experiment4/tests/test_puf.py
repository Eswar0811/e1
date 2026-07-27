from __future__ import annotations

from experiment4.crypto import puf
from experiment4.tests.conftest import NODE_ID
from puf_simulation.config.schema import EnrollmentConfig


def test_provisioning_yields_128_bit_key(provisioned_device):
    assert provisioned_device.device_key.length_bits == 128
    assert len(provisioned_device.device_key.key_bytes) == 16


def test_fresh_boots_reconstruct_the_same_enrolled_key(provisioned_device, ecc, crypto_config):
    for i in range(5):
        noisy = puf.draw_noisy_boot(provisioned_device, boot_index=1000 + i)
        key, result = puf.reconstruct_device_key(noisy, provisioned_device.helper, ecc, crypto_config, node_id=NODE_ID)
        assert result.success
        assert key is not None
        assert key.key_bytes == provisioned_device.device_key.key_bytes


def test_wrong_helper_data_fails_checksum(provisioned_device, ecc, crypto_config):
    other = puf.provision_device(
        2,
        synthetic_config=provisioned_device.sram_generator.config.model_copy(update={"seed": 4242}),
        enrollment_config=EnrollmentConfig(boot_count=8, device_id="other-device"),
        ecc=ecc,
        crypto_config=crypto_config,
        rng_seed=1234,
    )
    noisy = puf.draw_noisy_boot(provisioned_device, boot_index=2000)
    key, result = puf.reconstruct_device_key(noisy, other.helper, ecc, crypto_config, node_id=NODE_ID)
    assert key is None
    assert not result.success
