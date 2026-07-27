"""Data models shared by every stage of the PUF pipeline.

These are the types that flow from :mod:`puf_simulation.synthetic` through
:mod:`puf_simulation.enrollment`, :mod:`puf_simulation.helper_data`,
:mod:`puf_simulation.reconstruction`, and :mod:`puf_simulation.crypto`.
Keeping them independent of *how* an :class:`SRAMImage` was produced (a
synthetic model today, a real ESP32 cold-boot capture tomorrow) is what
lets the rest of the pipeline stay unchanged across that migration -- see
the top-level ``puf_simulation/README.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import IntEnum, StrEnum
from typing import Any

import numpy as np

from puf_simulation.core.math_utils import bits_to_bytes


class CellStabilityCategory(IntEnum):
    """Intrinsic per-cell physical stability class assigned at "fabrication"."""

    STABLE = 0
    WEAK = 1
    UNSTABLE = 2


class ReliabilityClass(StrEnum):
    """Enrollment-time classification of a cell's observed reliability."""

    HIGHLY_RELIABLE = "highly_reliable"
    RELIABLE = "reliable"
    WEAK = "weak"
    UNSTABLE = "unstable"
    DISCARDED = "discarded"


def utc_timestamp() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class SRAMImage:
    """One SRAM power-up capture -- synthetic or (eventually) real hardware.

    ``bits`` is a flat 0/1 ``uint8`` array, one entry per bit, MSB-first
    within each byte. This is the single type both the synthetic generator
    and (in the future) a firmware/serial SRAM dump reader must produce.
    """

    bits: np.ndarray
    memory_size_bytes: int
    boot_index: int
    seed: int
    temperature_c: float = 25.0
    voltage_v: float = 3.3
    aging_cycles: int = 0
    source: str = "synthetic"
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        expected = self.memory_size_bytes * 8
        if self.bits.size != expected:
            raise ValueError(f"expected {expected} bits for {self.memory_size_bytes}B, got {self.bits.size}")

    @property
    def num_bits(self) -> int:
        return int(self.bits.size)

    def to_bytes(self) -> bytes:
        return bits_to_bytes(self.bits)


@dataclass(slots=True)
class CellProfile:
    """Intrinsic per-cell physical parameters, fixed for a given seed+size.

    Analogous to the fixed threshold-voltage mismatch of real SRAM cells:
    generated once by :class:`puf_simulation.synthetic.generator.SRAMGenerator`
    and reused for every simulated boot of that "device".
    """

    bias: np.ndarray
    ideal_bits: np.ndarray
    category: np.ndarray
    base_flip_probability: np.ndarray

    @property
    def num_cells(self) -> int:
        return int(self.bias.size)


@dataclass(slots=True)
class EnrollmentMetadata:
    memory_size_bytes: int
    boot_count: int
    seed: int
    device_id: str
    reliable_bit_count: int
    timestamp: str = field(default_factory=utc_timestamp)

    def to_dict(self) -> dict[str, Any]:
        return {
            "memory_size_bytes": self.memory_size_bytes,
            "boot_count": self.boot_count,
            "seed": self.seed,
            "device_id": self.device_id,
            "reliable_bit_count": self.reliable_bit_count,
            "timestamp": self.timestamp,
        }


@dataclass(slots=True)
class EnrollmentResult:
    """Output of the enrollment engine: the per-cell reliability profile of a device."""

    reference_response: np.ndarray
    reliability_mask: np.ndarray
    reliability_class: np.ndarray
    confidence: np.ndarray
    flip_probability: np.ndarray
    entropy: np.ndarray
    reliability_score: np.ndarray
    ci_low: np.ndarray
    ci_high: np.ndarray
    metadata: EnrollmentMetadata

    @property
    def num_bits(self) -> int:
        return int(self.reference_response.size)


@dataclass(slots=True)
class HelperData:
    """Public fuzzy-extractor helper data (code-offset construction).

    Contains no secret material: ``positions``/``helper_bits`` reveal which
    cells were used and their XOR mask, and ``secret_checksum`` is a
    one-way hash used only to *verify* a reconstructed secret, never to
    recover it. Safe to store in NVS / export to the enrolling host.
    """

    positions: np.ndarray
    helper_bits: np.ndarray
    secret_checksum: bytes
    secret_length_bits: int
    codeword_length_bits: int
    ecc_name: str
    ecc_params: dict[str, Any]
    metadata: EnrollmentMetadata


@dataclass(slots=True)
class ReconstructionResult:
    """Output of the reconstruction engine for one noisy SRAM capture."""

    success: bool
    recovered_secret: np.ndarray | None
    residual_errors_pre_ecc: int
    residual_errors_post_ecc: int
    confidence: float
    diagnostics: dict[str, Any]


@dataclass(slots=True)
class DeviceKey:
    """A derived device key. ``key_bytes`` is the only sensitive field."""

    key_bytes: bytes
    length_bits: int
    algorithm: str

    def fingerprint(self) -> str:
        """A short, non-secret identifier safe to log (SHA-256 prefix)."""
        import hashlib

        return hashlib.sha256(self.key_bytes).hexdigest()[:16]

    def __repr__(self) -> str:  # never print key material by accident
        return (
            f"DeviceKey(length_bits={self.length_bits}, algorithm={self.algorithm!r}, "
            f"fingerprint={self.fingerprint()!r})"
        )
