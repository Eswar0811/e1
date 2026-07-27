#!/usr/bin/env python3
"""End-to-end example: enrollment -> helper data -> noisy reconstruction ->
key derivation -> a small Monte Carlo sweep -> figures, all via the plain
Python API (no CLI). Run with:

    .venv/bin/python -m puf_simulation.scripts.full_pipeline_demo
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from puf_simulation.config.loader import load_full_config
from puf_simulation.crypto.kdf import derive_key, verify_key
from puf_simulation.enrollment.engine import EnrollmentEngine
from puf_simulation.enrollment.reliability import class_counts
from puf_simulation.experiments.monte_carlo import MonteCarloRunner
from puf_simulation.helper_data.ecc import create_ecc
from puf_simulation.helper_data.generator import HelperDataGenerator
from puf_simulation.reconstruction.engine import ReconstructionEngine
from puf_simulation.statistics.engine import StatisticsEngine
from puf_simulation.synthetic.generator import SRAMGenerator
from puf_simulation.synthetic.noise import NoiseProfile
from puf_simulation.visualization.plots import save_all_monte_carlo_plots


def main() -> None:
    cfg = load_full_config()

    # Phase D1/D2/D3 -- fabricate a device, enroll it.
    generator = SRAMGenerator(cfg.synthetic)
    enrollment = EnrollmentEngine(cfg.enrollment).enroll(generator)
    print(
        f"enrolled {enrollment.metadata.device_id}: "
        f"{enrollment.metadata.reliable_bit_count}/{enrollment.num_bits} reliable bits"
    )
    print("reliability classes:", class_counts(enrollment.reliability_class))

    # Phase D4/D5 -- publish helper data (code-offset fuzzy extractor).
    ecc = create_ecc(cfg.reconstruction.ecc)
    helper, secret = HelperDataGenerator(ecc).generate(enrollment, np.random.default_rng(1))
    enrolled_key = derive_key(secret, cfg.crypto)
    print(f"enrolled device key fingerprint: {enrolled_key.fingerprint()}")

    # Phase D6/D7 -- reconstruct from a noisy re-capture, re-derive the key.
    noisy = generator.generate_boot(999, noise=NoiseProfile(random_flip_prob=0.03))
    engine = ReconstructionEngine(ecc, max_residual_errors_warn=cfg.reconstruction.max_residual_errors_warn)
    result = engine.reconstruct(noisy, helper)
    print(f"reconstruction: success={result.success} confidence={result.confidence:.3f}")
    if result.success and result.recovered_secret is not None:
        recovered_key = derive_key(result.recovered_secret, cfg.crypto)
        print(f"keys match: {verify_key(enrolled_key, recovered_key)}")

    # Phase D8/D9/D10 -- a small Monte Carlo noise sweep + summary stats.
    runner = MonteCarloRunner(cfg.synthetic, cfg.enrollment, cfg.reconstruction, cfg.crypto)
    trials = runner.run(noise_levels=[0.0, 0.02, 0.05, 0.1], trials_per_level=25, base_seed=777)
    summary = StatisticsEngine.summarize_by_group(trials, "noise_level", "ber")
    print(summary.to_string(index=False))

    # Phase D11 -- figures.
    out_dir = Path("puf_simulation/reports/demo_plots")
    written = save_all_monte_carlo_plots(trials, out_dir, cfg.plots)
    print(f"wrote {len(written)} figures to {out_dir}")


if __name__ == "__main__":
    main()
