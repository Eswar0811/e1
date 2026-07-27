"""Phase D8/D9 -- Monte Carlo enrollment/reconstruction trials.

For each simulated "device" (a ``(memory_size_bytes, seed)`` pair), enrolls
once, then reconstructs against independently noisy re-captures at every
configured noise level -- a paired design (each device seen at every noise
level) that reduces variance versus resampling a fresh device per trial.
Every trial is reproducible from ``base_seed``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from puf_simulation.config.schema import CryptoConfig, EnrollmentConfig, ReconstructionConfig, SyntheticConfig
from puf_simulation.core.math_utils import hamming_distance
from puf_simulation.crypto.kdf import derive_key, verify_key
from puf_simulation.enrollment.engine import EnrollmentEngine
from puf_simulation.helper_data.ecc import create_ecc
from puf_simulation.helper_data.generator import HelperDataGenerator, InsufficientReliableBitsError
from puf_simulation.reconstruction.engine import ReconstructionEngine
from puf_simulation.synthetic.generator import SRAMGenerator
from puf_simulation.synthetic.noise import NoiseProfile

# Offset applied to boot indices used for noisy re-captures, kept well clear
# of the 0..boot_count-1 range consumed during enrollment.
_RECAPTURE_BOOT_INDEX_OFFSET = 500_000

# Sentinel spawn_key for the helper-data secret RNG, namespaced far above any
# realistic boot_index (SRAMGenerator._boot_rng uses spawn_key=(boot_index,)
# on the same device_seed) so the two streams can never collide.
_HELPER_SECRET_SPAWN_KEY = 2**32 - 1


@dataclass(slots=True)
class TrialResult:
    noise_level: float
    trial_index: int
    device_seed: int
    reliable_bit_count: int
    enrollment_ok: bool
    reconstruction_success: bool
    key_reproducible: bool
    errors_corrected: int
    ber: float


class MonteCarloRunner:
    """Runs enrollment + reconstruction trials across a grid of noise levels."""

    def __init__(
        self,
        synthetic_config: SyntheticConfig,
        enrollment_config: EnrollmentConfig,
        reconstruction_config: ReconstructionConfig,
        crypto_config: CryptoConfig,
    ) -> None:
        self.synthetic_config = synthetic_config
        self.enrollment_config = enrollment_config
        self.reconstruction_config = reconstruction_config
        self.crypto_config = crypto_config

    def _run_one_trial(self, noise_level: float, trial_index: int, base_seed: int) -> TrialResult:
        device_seed = base_seed + trial_index
        gen = SRAMGenerator(self.synthetic_config.model_copy(update={"seed": device_seed}))
        enrollment = EnrollmentEngine(self.enrollment_config).enroll(gen)
        ecc = create_ecc(self.reconstruction_config.ecc)

        try:
            helper_seed_seq = np.random.SeedSequence(device_seed, spawn_key=(_HELPER_SECRET_SPAWN_KEY,))
            helper, secret = HelperDataGenerator(ecc).generate(enrollment, np.random.default_rng(helper_seed_seq))
        except InsufficientReliableBitsError:
            return TrialResult(
                noise_level=noise_level,
                trial_index=trial_index,
                device_seed=device_seed,
                reliable_bit_count=enrollment.metadata.reliable_bit_count,
                enrollment_ok=False,
                reconstruction_success=False,
                key_reproducible=False,
                errors_corrected=-1,
                ber=float("nan"),
            )

        enrolled_key = derive_key(secret, self.crypto_config)
        noisy = gen.generate_boot(
            _RECAPTURE_BOOT_INDEX_OFFSET + trial_index,
            noise=NoiseProfile(random_flip_prob=noise_level),
        )
        recon = ReconstructionEngine(
            ecc, max_residual_errors_warn=self.reconstruction_config.max_residual_errors_warn
        ).reconstruct(noisy, helper)

        ber = hamming_distance(noisy.bits[helper.positions], enrollment.reference_response[helper.positions]) / max(
            helper.codeword_length_bits, 1
        )
        key_reproducible = False
        if recon.success and recon.recovered_secret is not None:
            recon_key = derive_key(recon.recovered_secret, self.crypto_config)
            key_reproducible = verify_key(enrolled_key, recon_key)

        return TrialResult(
            noise_level=noise_level,
            trial_index=trial_index,
            device_seed=device_seed,
            reliable_bit_count=enrollment.metadata.reliable_bit_count,
            enrollment_ok=True,
            reconstruction_success=recon.success,
            key_reproducible=key_reproducible,
            errors_corrected=int(recon.diagnostics.get("errors_corrected", -1)),
            ber=ber,
        )

    def run(
        self,
        *,
        noise_levels: list[float] | None = None,
        trials_per_level: int | None = None,
        base_seed: int | None = None,
    ) -> pd.DataFrame:
        mc = self.reconstruction_config.monte_carlo
        levels = noise_levels if noise_levels is not None else mc.noise_levels
        trials = trials_per_level if trials_per_level is not None else mc.trials_per_level
        seed = base_seed if base_seed is not None else mc.base_seed

        results = [self._run_one_trial(level, trial_index, seed) for level in levels for trial_index in range(trials)]
        return pd.DataFrame([asdict(r) for r in results])
