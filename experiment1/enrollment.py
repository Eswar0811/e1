"""Experiment 1 -- majority-vote enrollment + ECC-based helper data.

:class:`EnrollmentEngine` implements the majority vote itself (new code --
it operates on raw byte/bit captures from real hardware or the simulator,
not on ``puf_simulation``'s synthetic-generator-specific types).
:class:`HelperDataGenerator` implements the standard code-offset
fuzzy-extractor construction, but delegates the actual error-correcting
code to :func:`build_ecc`, which maps ``configs/experiment1.yaml``'s
``ecc:`` section onto ``puf_simulation.helper_data.ecc.create_ecc`` --
repetition code is real, BCH/Reed-Solomon are documented placeholders --
rather than reimplementing any ECC backend here. Swapping ``ecc.name``
changes the backend with no code change in this module.
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
from pathlib import Path

import numpy as np

from experiment1.config import ECCConfig, Experiment1Config
from experiment1.models import EnrollmentMetadata, EnrollmentResult, HelperData, RawCapture
from puf_simulation.core.math_utils import bits_to_bytes

logger = logging.getLogger(__name__)


def build_ecc(config: ECCConfig):
    """Translate Experiment 1's :class:`~experiment1.config.ECCConfig` into
    a real :class:`puf_simulation.helper_data.ecc.base.ECCCode` instance."""
    from puf_simulation.config.schema import ECCConfig as PufECCConfig
    from puf_simulation.config.schema import ECCName as PufECCName
    from puf_simulation.helper_data.ecc import create_ecc

    puf_cfg = PufECCConfig(
        name=PufECCName(config.name.value),
        repetition_factor=config.repetition_factor,
        secret_length_bits=config.secret_length_bits,
    )
    return create_ecc(puf_cfg)


class EnrollmentEngine:
    """Majority-vote enrollment over ``captures_per_board`` cold-boot captures."""

    def __init__(self, config: Experiment1Config) -> None:
        self.config = config

    def enroll(self, captures: list[RawCapture], board: str | None = None) -> EnrollmentResult:
        """For every bit position, majority-vote the value across ``captures``."""
        if not captures:
            raise ValueError("enroll() requires at least one capture")
        board_name = board if board is not None else captures[0].metadata.board
        bit_length = captures[0].num_bits
        for capture in captures:
            if capture.num_bits != bit_length:
                raise ValueError(f"capture bit-length mismatch: {capture.num_bits} vs {bit_length}")

        stacked = np.stack([c.bits for c in captures])  # (n_captures, bit_length)
        ones_fraction = stacked.mean(axis=0)
        reference_bits = (ones_fraction >= self.config.majority_threshold).astype(np.uint8)

        # Fraction of captures agreeing with the majority-vote outcome at
        # each bit -- 1.0 for a cell that never flipped, 0.5 for a
        # perfectly metastable (50/50) cell.
        agreement_fraction = np.where(reference_bits == 1, ones_fraction, 1.0 - ones_fraction)
        confidence = 2.0 * np.abs(agreement_fraction - 0.5)
        reliability_mask = confidence >= self.config.helper_data.reliability_mask_threshold

        metadata = EnrollmentMetadata(
            board=board_name,
            capture_count=len(captures),
            bit_length=bit_length,
            majority_threshold=self.config.majority_threshold,
        )
        return EnrollmentResult(
            reference_bits=reference_bits,
            agreement_fraction=agreement_fraction,
            confidence=confidence,
            reliability_mask=reliability_mask,
            metadata=metadata,
        )

    @staticmethod
    def save(result: EnrollmentResult, out_dir: Path) -> tuple[Path, Path]:
        """Write ``reference.bin`` (packed bits) and ``reference.csv`` (per-bit detail)."""
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        bin_path = out_dir / "reference.bin"
        bin_path.write_bytes(bits_to_bytes(result.reference_bits))

        csv_path = out_dir / "reference.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["bit_index", "reference_bit", "agreement_fraction", "confidence", "reliable"])
            for i in range(result.num_bits):
                writer.writerow(
                    [
                        i,
                        int(result.reference_bits[i]),
                        f"{result.agreement_fraction[i]:.6f}",
                        f"{result.confidence[i]:.6f}",
                        bool(result.reliability_mask[i]),
                    ]
                )
        return bin_path, csv_path

    @staticmethod
    def load_reference(csv_path: Path, metadata: EnrollmentMetadata) -> EnrollmentResult:
        """Reload an :class:`EnrollmentResult` from a ``reference.csv`` written by :meth:`save`."""
        rows = []
        with Path(csv_path).open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        reference_bits = np.array([int(r["reference_bit"]) for r in rows], dtype=np.uint8)
        agreement_fraction = np.array([float(r["agreement_fraction"]) for r in rows], dtype=np.float64)
        confidence = np.array([float(r["confidence"]) for r in rows], dtype=np.float64)
        reliability_mask = np.array([r["reliable"] == "True" for r in rows], dtype=bool)
        return EnrollmentResult(
            reference_bits=reference_bits,
            agreement_fraction=agreement_fraction,
            confidence=confidence,
            reliability_mask=reliability_mask,
            metadata=metadata,
        )


class InsufficientReliableBitsError(RuntimeError):
    """Raised when enrollment didn't yield enough reliable cells for the ECC's codeword."""


class HelperDataGenerator:
    """Code-offset fuzzy-extractor helper data generation.

    Standard construction: a fresh random ``secret`` is ECC-encoded into a
    codeword, then XORed with the device's reference bits at a fixed set
    of reliable cell positions to produce ``helper_bits``. Neither the
    secret nor the reference bits are stored in the output -- only
    ``helper_bits``, the reliable ``positions``, and a SHA-256 checksum of
    the secret (used only to *verify* a reconstruction, never to recover
    the secret from the checksum).
    """

    def __init__(self, config: Experiment1Config) -> None:
        self.config = config
        self.ecc = build_ecc(config.ecc)

    def generate(
        self, enrollment: EnrollmentResult, rng: np.random.Generator | None = None
    ) -> tuple[HelperData, np.ndarray]:
        """Returns ``(helper_data, secret_bits)``. ``secret_bits`` is the
        only sensitive output -- callers should derive a key from it
        (:class:`experiment1.reconstruction.KeyDerivation`) and not persist
        it directly."""
        rng = rng if rng is not None else np.random.default_rng(self.config.simulation.seed)
        needed = self.ecc.codeword_length_bits
        reliable_positions = np.flatnonzero(enrollment.reliability_mask)
        if reliable_positions.size < needed:
            raise InsufficientReliableBitsError(
                f"ECC codeword needs {needed} reliable bits, enrollment only produced "
                f"{reliable_positions.size} for board {enrollment.metadata.board} (lower "
                f"helper_data.reliability_mask_threshold, increase captures_per_board, or "
                f"pick a lower-rate ECC)"
            )
        positions = reliable_positions[:needed].astype(np.uint32)
        reference_bits = enrollment.reference_bits[positions]

        secret_bits = rng.integers(0, 2, size=self.ecc.secret_length_bits, dtype=np.uint8)
        codeword = self.ecc.encode(secret_bits)
        helper_bits = np.bitwise_xor(codeword, reference_bits).astype(np.uint8)
        checksum = hashlib.sha256(bits_to_bytes(secret_bits)).digest()

        helper = HelperData(
            board=enrollment.metadata.board,
            positions=positions,
            helper_bits=helper_bits,
            secret_checksum=checksum,
            secret_length_bits=self.ecc.secret_length_bits,
            codeword_length_bits=self.ecc.codeword_length_bits,
            ecc_name=self.ecc.name,
            ecc_params=self.ecc.params(),
            metadata=enrollment.metadata,
        )
        return helper, secret_bits

    @staticmethod
    def save(helper: HelperData, out_dir: Path) -> Path:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "helper_data.json"
        payload = {
            "board": helper.board,
            "positions": helper.positions.tolist(),
            "helper_bits": helper.helper_bits.tolist(),
            "secret_checksum": helper.secret_checksum.hex(),
            "secret_length_bits": helper.secret_length_bits,
            "codeword_length_bits": helper.codeword_length_bits,
            "ecc_name": helper.ecc_name,
            "ecc_params": helper.ecc_params,
            "metadata": helper.metadata.to_dict(),
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path

    @staticmethod
    def load(path: Path) -> HelperData:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        meta_dict = dict(data["metadata"])
        meta_dict.pop("timestamp", None)
        metadata = EnrollmentMetadata(
            board=meta_dict["board"],
            capture_count=meta_dict["capture_count"],
            bit_length=meta_dict["bit_length"],
            majority_threshold=meta_dict["majority_threshold"],
        )
        return HelperData(
            board=data["board"],
            positions=np.array(data["positions"], dtype=np.uint32),
            helper_bits=np.array(data["helper_bits"], dtype=np.uint8),
            secret_checksum=bytes.fromhex(data["secret_checksum"]),
            secret_length_bits=data["secret_length_bits"],
            codeword_length_bits=data["codeword_length_bits"],
            ecc_name=data["ecc_name"],
            ecc_params=data["ecc_params"],
            metadata=metadata,
        )
