from __future__ import annotations

from puf_simulation.experiments.monte_carlo import MonteCarloRunner


def test_monte_carlo_runs_and_returns_expected_shape(
    synthetic_config, enrollment_config, reconstruction_config, crypto_config
):
    runner = MonteCarloRunner(synthetic_config, enrollment_config, reconstruction_config, crypto_config)
    df = runner.run(noise_levels=[0.0, 0.1], trials_per_level=4, base_seed=500)
    assert len(df) == 8
    assert set(df["noise_level"].unique()) == {0.0, 0.1}
    for column in ("reconstruction_success", "key_reproducible", "enrollment_ok", "ber", "reliable_bit_count"):
        assert column in df.columns


def test_monte_carlo_is_reproducible(synthetic_config, enrollment_config, reconstruction_config, crypto_config):
    runner = MonteCarloRunner(synthetic_config, enrollment_config, reconstruction_config, crypto_config)
    df_a = runner.run(noise_levels=[0.0, 0.05], trials_per_level=3, base_seed=42)
    df_b = runner.run(noise_levels=[0.0, 0.05], trials_per_level=3, base_seed=42)
    assert df_a.equals(df_b)


def test_zero_noise_trials_mostly_succeed(synthetic_config, enrollment_config, reconstruction_config, crypto_config):
    runner = MonteCarloRunner(synthetic_config, enrollment_config, reconstruction_config, crypto_config)
    df = runner.run(noise_levels=[0.0], trials_per_level=10, base_seed=900)
    assert df["reconstruction_success"].mean() > 0.7


def test_success_implies_key_reproducible(synthetic_config, enrollment_config, reconstruction_config, crypto_config):
    runner = MonteCarloRunner(synthetic_config, enrollment_config, reconstruction_config, crypto_config)
    df = runner.run(noise_levels=[0.0, 0.05], trials_per_level=6, base_seed=321)
    successful = df[df["reconstruction_success"]]
    assert successful["key_reproducible"].all()


def test_uses_reconstruction_config_defaults_when_not_overridden(
    synthetic_config, enrollment_config, reconstruction_config, crypto_config
):
    runner = MonteCarloRunner(synthetic_config, enrollment_config, reconstruction_config, crypto_config)
    df = runner.run()
    mc = reconstruction_config.monte_carlo
    assert len(df) == len(mc.noise_levels) * mc.trials_per_level
