from __future__ import annotations

from puf_simulation.config.schema import PlotsConfig
from puf_simulation.experiments.monte_carlo import MonteCarloRunner
from puf_simulation.visualization.plots import (
    save_all_enrollment_plots,
    save_all_monte_carlo_plots,
)


def small_plots_config() -> PlotsConfig:
    return PlotsConfig(dpi=300, formats=["png"], figure_width_in=3.0, figure_height_in=2.0)


def test_enrollment_plots_write_nonempty_files(enrollment_result, tmp_path):
    written = save_all_enrollment_plots(
        enrollment_result.reliability_score,
        enrollment_result.confidence,
        enrollment_result.metadata.memory_size_bytes,
        tmp_path,
        small_plots_config(),
    )
    assert len(written) == 4
    for path in written:
        assert path.exists()
        assert path.stat().st_size > 0


def test_monte_carlo_plots_write_nonempty_files(
    synthetic_config, enrollment_config, reconstruction_config, crypto_config, tmp_path
):
    runner = MonteCarloRunner(synthetic_config, enrollment_config, reconstruction_config, crypto_config)
    df = runner.run(noise_levels=[0.0, 0.05], trials_per_level=5, base_seed=7)
    written = save_all_monte_carlo_plots(df, tmp_path, small_plots_config())
    assert len(written) >= 4
    for path in written:
        assert path.exists()
        assert path.stat().st_size > 0


def test_multiple_formats_all_written(enrollment_result, tmp_path):
    from puf_simulation.visualization.plots import plot_bit_stability_histogram

    config = PlotsConfig(dpi=300, formats=["png", "svg"], figure_width_in=3.0, figure_height_in=2.0)
    written = plot_bit_stability_histogram(enrollment_result.confidence, tmp_path / "hist", config)
    suffixes = {p.suffix for p in written}
    assert suffixes == {".png", ".svg"}
