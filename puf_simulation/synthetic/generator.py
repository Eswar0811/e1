"""``SRAMGenerator`` -- the configurable SRAM startup model (Phase D1).

Each simulated device is defined by a ``(memory_size_bytes, seed)`` pair.
From that seed the generator fabricates a fixed :class:`CellProfile` (an
intrinsic bias and stability category per cell, analogous to real SRAM's
fixed threshold-voltage mismatch), then produces as many independent,
reproducible power-up images ("boots") from that profile as requested --
optionally under temperature/voltage/aging stress and/or extra injected
noise (:class:`puf_simulation.synthetic.noise.NoiseProfile`).
"""

from __future__ import annotations

import numpy as np

from puf_simulation.config.schema import SyntheticConfig
from puf_simulation.core.models import CellProfile, CellStabilityCategory, SRAMImage
from puf_simulation.synthetic.noise import NoiseProfile, aging_bias_bonus, effective_flip_probability


class SRAMGenerator:
    """Fabricates one simulated device's SRAM and generates power-up captures."""

    def __init__(self, config: SyntheticConfig) -> None:
        self.config = config
        self._fab_rng = np.random.default_rng(config.seed)
        self.profile = self._fabricate_cell_profile()

    @property
    def num_bits(self) -> int:
        return self.config.memory_size_bytes * 8

    @staticmethod
    def _boot_rng(seed: int, boot_index: int) -> np.random.Generator:
        """Independent, reproducible RNG stream for one boot index.

        ``default_rng((seed, boot_index))`` looks like it should give
        independent streams per index, but a plain-tuple entropy of
        ``(seed, 0)`` collapses to the *same* stream as ``default_rng(seed)``
        -- silently correlating boot 0 with the fabrication RNG. Deriving a
        child ``SeedSequence`` via ``spawn_key`` avoids that (children are
        always statistically independent of the parent and each other) and
        is O(1) per call, unlike ``SeedSequence.spawn(n)``, which matters
        since Monte Carlo sweeps call this with thousands of indices.
        """
        seed_seq = np.random.SeedSequence(seed, spawn_key=(boot_index,))
        return np.random.default_rng(seed_seq)

    def _fabricate_cell_profile(self) -> CellProfile:
        n = self.num_bits
        mix = self.config.cell_mix
        ranges = self.config.flip_probability_ranges
        rng = self._fab_rng

        category = rng.choice(
            [CellStabilityCategory.STABLE, CellStabilityCategory.WEAK, CellStabilityCategory.UNSTABLE],
            size=n,
            p=[mix.stable_fraction, mix.weak_fraction, mix.unstable_fraction],
        ).astype(np.int8)

        bias_low, bias_high = self.config.bias_range
        bias_magnitude = np.empty(n, dtype=np.float64)
        base_flip_probability = np.empty(n, dtype=np.float64)
        category_ranges = {
            CellStabilityCategory.STABLE: ranges.stable,
            CellStabilityCategory.WEAK: ranges.weak,
            CellStabilityCategory.UNSTABLE: ranges.unstable,
        }
        # Unstable cells sit near a metastable threshold (bias magnitude near
        # zero); stable cells sit far from it -- so bias magnitude is drawn
        # inversely to the category's nominal flip-probability range.
        span = bias_high - bias_low
        magnitude_ranges = {
            CellStabilityCategory.STABLE: (bias_low + 0.6 * span, bias_high),
            CellStabilityCategory.WEAK: (bias_low + 0.15 * span, bias_low + 0.6 * span),
            CellStabilityCategory.UNSTABLE: (bias_low, bias_low + 0.15 * span),
        }
        for cat in (CellStabilityCategory.STABLE, CellStabilityCategory.WEAK, CellStabilityCategory.UNSTABLE):
            mask = category == cat
            count = int(mask.sum())
            if count == 0:
                continue
            lo, hi = magnitude_ranges[cat]
            bias_magnitude[mask] = rng.uniform(lo, hi, size=count)
            flo, fhi = category_ranges[cat]
            base_flip_probability[mask] = rng.uniform(flo, fhi, size=count)

        sign = rng.choice([-1.0, 1.0], size=n)
        bias = sign * bias_magnitude
        ideal_bits = (bias > 0).astype(np.uint8)

        return CellProfile(
            bias=bias, ideal_bits=ideal_bits, category=category, base_flip_probability=base_flip_probability
        )

    def generate_ideal_image(self) -> SRAMImage:
        """The noise-free power-up pattern (bias sign only) -- boot_index=-1."""
        return SRAMImage(
            bits=self.profile.ideal_bits.copy(),
            memory_size_bytes=self.config.memory_size_bytes,
            boot_index=-1,
            seed=self.config.seed,
            temperature_c=self.config.environment.nominal_temperature_c,
            voltage_v=self.config.environment.nominal_voltage_v,
            aging_cycles=0,
            metadata={"kind": "ideal"},
        )

    def generate_boot(
        self,
        boot_index: int,
        *,
        temperature_c: float | None = None,
        voltage_v: float | None = None,
        aging_cycles: int = 0,
        noise: NoiseProfile | None = None,
        rng: np.random.Generator | None = None,
    ) -> SRAMImage:
        """One reproducible power-up capture.

        Reproducibility: with the same generator (``seed``) and the same
        ``boot_index`` (used to derive a per-boot RNG stream when ``rng`` is
        not supplied), the returned image is identical across runs.
        """
        env = self.config.environment
        temperature_c = env.nominal_temperature_c if temperature_c is None else temperature_c
        voltage_v = env.nominal_voltage_v if voltage_v is None else voltage_v
        boot_rng = rng if rng is not None else self._boot_rng(self.config.seed, boot_index)

        bias = self.profile.bias
        if aging_cycles:
            bonus = aging_bias_bonus(aging_cycles, env)
            bias = np.sign(bias) * np.minimum(np.abs(bias) + bonus, 1.0)
        ideal_bits = (bias > 0).astype(np.uint8)

        flip_p = effective_flip_probability(
            self.profile.base_flip_probability,
            temperature_c=temperature_c,
            voltage_v=voltage_v,
            aging_cycles=aging_cycles,
            config=env,
        )
        flips = boot_rng.random(self.num_bits) < flip_p
        bits = ideal_bits ^ flips.astype(np.uint8)

        if noise is not None:
            bits = noise.apply(bits, boot_rng)

        return SRAMImage(
            bits=bits,
            memory_size_bytes=self.config.memory_size_bytes,
            boot_index=boot_index,
            seed=self.config.seed,
            temperature_c=temperature_c,
            voltage_v=voltage_v,
            aging_cycles=aging_cycles,
            metadata={"kind": "boot"},
        )

    def generate_boots(
        self,
        count: int,
        *,
        start_index: int = 0,
        temperature_c: float | None = None,
        voltage_v: float | None = None,
        aging_cycles: int = 0,
        noise: NoiseProfile | None = None,
    ) -> list[SRAMImage]:
        """Convenience: ``count`` independent boots at fixed environment settings."""
        return [
            self.generate_boot(
                start_index + i,
                temperature_c=temperature_c,
                voltage_v=voltage_v,
                aging_cycles=aging_cycles,
                noise=noise,
            )
            for i in range(count)
        ]
