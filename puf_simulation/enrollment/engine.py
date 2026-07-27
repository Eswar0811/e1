"""Phase D2 -- the enrollment engine.

Mirrors the embedded firmware's enrollment process: boot the device
(here, the synthetic generator) ``boot_count`` times, and for every memory
cell compute a majority-vote reference bit, a confidence score, and a
reliability classification (:mod:`puf_simulation.enrollment.reliability`).

:meth:`EnrollmentEngine.enroll_from_boots` takes a raw ``(boot_count,
num_bits)`` array and has no dependency on the synthetic generator -- it is
the exact call a firmware-integration layer will make once real ESP32
cold-boot captures are available, via
:meth:`EnrollmentEngine.enroll_from_images`.
"""

from __future__ import annotations

import numpy as np

from puf_simulation.config.schema import EnrollmentConfig
from puf_simulation.core.models import EnrollmentMetadata, EnrollmentResult, SRAMImage
from puf_simulation.enrollment.reliability import ReliabilityAnalyzer
from puf_simulation.synthetic.generator import SRAMGenerator


class EnrollmentEngine:
    """Runs the enrollment workflow against a (synthetic or real) SRAM source."""

    def __init__(self, config: EnrollmentConfig) -> None:
        self.config = config
        self.analyzer = ReliabilityAnalyzer(config.reliability_thresholds)

    def enroll_from_images(self, images: list[SRAMImage]) -> EnrollmentResult:
        """Enroll from already-captured images (synthetic or real hardware)."""
        if len(images) < 2:
            raise ValueError("enrollment requires at least 2 boot images")
        sizes = {img.memory_size_bytes for img in images}
        if len(sizes) != 1:
            raise ValueError(f"all boot images must share one memory_size_bytes, got {sizes}")
        boots = np.stack([img.bits for img in images])
        return self.enroll_from_boots(
            boots,
            memory_size_bytes=images[0].memory_size_bytes,
            seed=images[0].seed,
        )

    def enroll_from_boots(self, boots: np.ndarray, *, memory_size_bytes: int, seed: int) -> EnrollmentResult:
        """Core algorithm: majority vote + reliability classification over a bit matrix."""
        stats = self.analyzer.analyze(boots)
        mask = stats.reliability_score >= self.config.reliability_mask_threshold
        metadata = EnrollmentMetadata(
            memory_size_bytes=memory_size_bytes,
            boot_count=int(boots.shape[0]),
            seed=seed,
            device_id=self.config.device_id,
            reliable_bit_count=int(mask.sum()),
        )
        return EnrollmentResult(
            reference_response=stats.majority_bit,
            reliability_mask=mask,
            reliability_class=stats.reliability_class,
            confidence=stats.confidence,
            flip_probability=stats.flip_probability,
            entropy=stats.entropy,
            reliability_score=stats.reliability_score,
            ci_low=stats.ci_low,
            ci_high=stats.ci_high,
            metadata=metadata,
        )

    def enroll(self, generator: SRAMGenerator, boot_count: int | None = None) -> EnrollmentResult:
        """Convenience: enroll directly against a :class:`SRAMGenerator`."""
        count = boot_count or self.config.boot_count
        images = generator.generate_boots(count)
        return self.enroll_from_images(images)
