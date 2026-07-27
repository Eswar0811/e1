"""Experiment 2 -- small shared helpers (logging setup, reproducible seeding)."""

from __future__ import annotations

import logging
import random

import numpy as np


def configure_logging(level: int = logging.INFO) -> None:
    """Idempotent ``logging.basicConfig`` -- safe to call from CLI commands and tests alike."""
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def set_global_seed(seed: int) -> None:
    """Seed the stdlib and numpy RNGs so a run's *simulated* traces (not the
    timing itself, which is real wall-clock) are reproducible."""
    random.seed(seed)
    np.random.seed(seed)
