"""Shared data models for Experiment 1 (real-hardware SRAM-PUF characterization).

These are the types that flow from :mod:`experiment1.capture` (one
:class:`RawCapture` per cold boot) through :mod:`experiment1.enrollment`
(:class:`EnrollmentResult`, :class:`HelperData`) and
:mod:`experiment1.reconstruction` (:class:`ReconstructionResult`) to
:mod:`experiment1.metrics`/:mod:`experiment1.analysis`
(:class:`DescriptiveStats`, :class:`BoardSummary`). Keeping them
independent of *how* a :class:`RawCapture` was produced (a real serial
capture today, ``puf_simulation``-backed simulation for hardware-free
development) is what lets every stage downstream stay unchanged across
that migration -- see ``experiment1/README.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import numpy as np


def utc_timestamp() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class CaptureMetadata:
    """Everything the firmware (or the simulator) reports about one capture."""

    board: str
    device_id: str
    capture_index: int
    bit_length: int
    firmware_version: str = "unknown"
    git_hash: str = "unknown"
    source: str = "simulated"
    crc32_ok: bool = True
    timestamp: str = field(default_factory=utc_timestamp)

    def to_dict(self) -> dict[str, Any]:
        return {
            "board": self.board,
            "device_id": self.device_id,
            "capture_index": self.capture_index,
            "bit_length": self.bit_length,
            "firmware_version": self.firmware_version,
            "git_hash": self.git_hash,
            "source": self.source,
            "crc32_ok": self.crc32_ok,
            "timestamp": self.timestamp,
        }


@dataclass(slots=True)
class RawCapture:
    """One cold-boot SRAM startup image -- real serial capture or simulated."""

    bits: np.ndarray
    metadata: CaptureMetadata

    def __post_init__(self) -> None:
        if self.bits.size != self.metadata.bit_length:
            raise ValueError(f"expected {self.metadata.bit_length} bits, got {self.bits.size}")

    @property
    def num_bits(self) -> int:
        return int(self.bits.size)

    def to_bytes(self) -> bytes:
        return np.packbits(self.bits.astype(np.uint8)).tobytes()


@dataclass(slots=True)
class EnrollmentMetadata:
    board: str
    capture_count: int
    bit_length: int
    majority_threshold: float
    timestamp: str = field(default_factory=utc_timestamp)

    def to_dict(self) -> dict[str, Any]:
        return {
            "board": self.board,
            "capture_count": self.capture_count,
            "bit_length": self.bit_length,
            "majority_threshold": self.majority_threshold,
            "timestamp": self.timestamp,
        }


@dataclass(slots=True)
class EnrollmentResult:
    """Per-board majority-vote enrollment output.

    ``agreement_fraction[i]`` is the fraction of enrollment captures whose
    bit ``i`` agreed with ``reference_bits[i]``; ``confidence[i] =
    2 * |agreement_fraction[i] - 0.5|`` is 0 for a fully metastable
    (50/50) cell and 1 for a cell that never flipped across every capture.
    """

    reference_bits: np.ndarray
    agreement_fraction: np.ndarray
    confidence: np.ndarray
    reliability_mask: np.ndarray
    metadata: EnrollmentMetadata

    @property
    def num_bits(self) -> int:
        return int(self.reference_bits.size)

    @property
    def reliable_bit_count(self) -> int:
        return int(np.count_nonzero(self.reliability_mask))


@dataclass(slots=True)
class HelperData:
    """Public fuzzy-extractor helper data (code-offset construction).

    Contains no secret material: ``positions``/``helper_bits`` reveal which
    cells were used and their XOR mask, and ``secret_checksum`` is a
    one-way hash used only to *verify* a reconstructed secret, never to
    recover it. Safe to persist alongside the reference on the host.
    """

    board: str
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
    """Output of the reconstruction engine for one fresh (noisy) capture."""

    board: str
    success: bool
    recovered_secret: np.ndarray | None
    residual_errors: int
    confidence: float
    device_key: bytes | None
    diagnostics: dict[str, Any]


@dataclass(slots=True)
class DescriptiveStats:
    """Mean/median/std/min/max + a confidence interval over one numeric column."""

    n: int
    mean: float
    median: float
    std: float
    minimum: float
    maximum: float
    ci_low: float
    ci_high: float


@dataclass(slots=True)
class BoardSummary:
    """One board's row in the ``summary.csv`` / report tables."""

    board: str
    ber_stats: DescriptiveStats
    """Intra-device bit error rate across fresh (post-enrollment) captures."""
    mean_inter_hd: float
    """Mean normalized Hamming distance between this board's reference and every other board's."""
    key_match_rate: float
    """Fraction of fresh captures whose reconstructed device key matched the enrolled reference key."""
    stability: float
    """``1 - mean(BER)`` -- 1.0 is a perfectly stable (never-flipping) device."""
