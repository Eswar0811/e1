"""Shared fast fixtures: small memory size / boot count / ECC so the suite
runs quickly, independent of the production defaults in puf_simulation/config/.
"""

from __future__ import annotations

import pytest

from puf_simulation.config.schema import (
    AppConfig,
    CryptoConfig,
    ECCConfig,
    ECCName,
    EnrollmentConfig,
    KDFAlgorithm,
    MonteCarloConfig,
    ReconstructionConfig,
    SyntheticConfig,
)
from puf_simulation.enrollment.engine import EnrollmentEngine
from puf_simulation.synthetic.generator import SRAMGenerator


@pytest.fixture
def synthetic_config() -> SyntheticConfig:
    return SyntheticConfig(memory_size_bytes=256, seed=1234)


@pytest.fixture
def enrollment_config() -> EnrollmentConfig:
    return EnrollmentConfig(boot_count=12, device_id="test-device", reliability_mask_threshold=0.85)


@pytest.fixture
def ecc_config() -> ECCConfig:
    return ECCConfig(name=ECCName.REPETITION, repetition_factor=3, secret_length_bits=16)


@pytest.fixture
def reconstruction_config(ecc_config: ECCConfig) -> ReconstructionConfig:
    return ReconstructionConfig(
        ecc=ecc_config,
        monte_carlo=MonteCarloConfig(trials_per_level=5, noise_levels=[0.0, 0.05], base_seed=99),
        max_residual_errors_warn=1,
    )


@pytest.fixture
def crypto_config() -> CryptoConfig:
    return CryptoConfig(algorithm=KDFAlgorithm.HKDF_SHA256, key_length_bits=128, hkdf_info="test-info")


@pytest.fixture
def app_config(tmp_path) -> AppConfig:
    return AppConfig(output_dir=str(tmp_path / "datasets"), reports_dir=str(tmp_path / "reports"))


@pytest.fixture
def generator(synthetic_config: SyntheticConfig) -> SRAMGenerator:
    return SRAMGenerator(synthetic_config)


@pytest.fixture
def enrollment_engine(enrollment_config: EnrollmentConfig) -> EnrollmentEngine:
    return EnrollmentEngine(enrollment_config)


@pytest.fixture
def enrollment_result(generator: SRAMGenerator, enrollment_engine: EnrollmentEngine):
    return enrollment_engine.enroll(generator)
