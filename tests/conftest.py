"""Shared fixtures for the Phase H test suite: isolated configs/keys/packets/IQ,
no dependency on the real ``authentication/data`` directory or checked-in configs.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np
import pytest

from authentication.config import AuthenticationConfig, EnergyConfig, RFCaptureConfig, RFModelConfig, RFSourceType
from fog.auth.crypto import compute_tag
from fog.protocol.enums import AuthLevel, PacketType
from fog.protocol.packet import Packet

NODE_ID = 1
TEST_KEY = bytes.fromhex("00112233445566778899aabbccddeeff00112233445566778899aabbccddee"[:32])
CHECKPOINT_PATH = Path(__file__).resolve().parents[1] / "experiment3" / "runs" / "checkpoints" / "best_model.pt"


@pytest.fixture
def key_hex() -> str:
    return TEST_KEY.hex()


def make_signed_packet(
    node_id: int = NODE_ID,
    key: bytes = TEST_KEY,
    sequence_number: int = 1,
    timestamp: int | None = None,
    payload: bytes = b"hello-world",
    packet_type: PacketType = PacketType.DATA,
) -> Packet:
    """Build a protocol-valid, HMAC-signed packet (mirrors fog/tests/conftest.py)."""
    packet = Packet(
        node_id=node_id,
        packet_type=packet_type,
        auth_level=AuthLevel.HMAC_SHA256,
        timestamp=timestamp if timestamp is not None else int(time.time()),
        sequence_number=sequence_number,
        nonce=os.urandom(8),
        payload=payload,
        rssi=-70.0,
        snr=6.0,
    )
    packet.auth_tag = compute_tag(key, packet, digest_size=16).ljust(16, b"\x00")
    packet.serialize()  # populates packet.crc
    return packet


@pytest.fixture
def signed_packet() -> Packet:
    return make_signed_packet()


def make_burst_iq(
    sample_rate_hz: float = 2_000_000.0,
    duration_s: float = 0.3,
    burst_freq_hz: float = 50_000.0,
    burst_fraction: float = 0.3,
    seed: int = 0,
) -> np.ndarray:
    """A synthetic IQ capture containing exactly one detectable burst (a pure
    tone well above the noise floor), for exercising
    :class:`authentication.rf_authenticator.RFAuthenticator` without needing
    real RTL-SDR hardware or the (very large) checked-in ``.iq`` captures."""
    n = int(sample_rate_hz * duration_s)
    rng = np.random.default_rng(seed)
    noise = (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64) * 0.01

    burst_len = int(n * burst_fraction)
    burst_start = (n - burst_len) // 2
    t = np.arange(burst_len) / sample_rate_hz
    tone = np.exp(1j * 2 * np.pi * burst_freq_hz * t).astype(np.complex64)

    iq = noise.copy()
    iq[burst_start : burst_start + burst_len] += tone * 0.5
    return iq


@pytest.fixture
def burst_iq() -> np.ndarray:
    return make_burst_iq()


@pytest.fixture
def rf_model_config(tmp_path: Path) -> RFModelConfig:
    return RFModelConfig(
        model_path=str(CHECKPOINT_PATH),
        device="cpu",
        keep_spectrograms=False,
        scratch_dir=str(tmp_path / "spectrograms"),
    )


@pytest.fixture
def auth_config(tmp_path: Path, rf_model_config: RFModelConfig) -> AuthenticationConfig:
    return AuthenticationConfig(
        model=rf_model_config,
        rf_capture=RFCaptureConfig(source_type=RFSourceType.SYNTHETIC),
        energy=EnergyConfig(),
        decisions_csv_path=str(tmp_path / "decisions.csv"),
    )


def has_checkpoint() -> bool:
    return CHECKPOINT_PATH.exists()


requires_checkpoint = pytest.mark.skipif(
    not has_checkpoint(), reason="experiment3/runs/checkpoints/best_model.pt not present (train Phase G first)"
)
