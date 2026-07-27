"""Shared fixtures for Experiment 4's tests: a tiny, fast-enrolling PUF
provisioning setup (small SRAM + few boots), so unit tests don't pay the
cost of the default config's 1024-byte/20-boot enrollment.
"""

from __future__ import annotations

import pytest

from experiment4.config import EcdhConfig
from experiment4.crypto import puf
from puf_simulation.config.schema import CryptoConfig, EnrollmentConfig, SyntheticConfig

NODE_ID = 1


@pytest.fixture
def ecc():
    return puf.build_ecc(repetition_factor=5, secret_length_bits=64)


@pytest.fixture
def crypto_config() -> CryptoConfig:
    return CryptoConfig(algorithm="hkdf-sha256", key_length_bits=128, hkdf_info="exp4-test")


@pytest.fixture
def ecdh_config() -> EcdhConfig:
    return EcdhConfig()


@pytest.fixture
def provisioned_device(ecc, crypto_config):
    synthetic = SyntheticConfig(memory_size_bytes=256, seed=11)
    enrollment = EnrollmentConfig(boot_count=8, device_id="exp4-test-device")
    return puf.provision_device(
        NODE_ID,
        synthetic_config=synthetic,
        enrollment_config=enrollment,
        ecc=ecc,
        crypto_config=crypto_config,
        rng_seed=99,
    )
