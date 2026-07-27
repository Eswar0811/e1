"""Early stopping (Phase F6)."""

from __future__ import annotations

from rf_pipeline.config.schema import EarlyStoppingConfig


class EarlyStopping:
    """Tracks the best (lowest) monitored value; ``should_stop`` flips once ``patience`` is exhausted."""

    def __init__(self, config: EarlyStoppingConfig) -> None:
        self.config = config
        self.best_value = float("inf")
        self.num_bad_epochs = 0
        self.should_stop = False

    def step(self, value: float) -> bool:
        """Record one epoch's value; returns ``should_stop``."""
        if not self.config.enabled:
            return False

        if value < self.best_value - self.config.min_delta:
            self.best_value = value
            self.num_bad_epochs = 0
        else:
            self.num_bad_epochs += 1

        self.should_stop = self.num_bad_epochs >= self.config.patience
        return self.should_stop
