"""Experiment 5 -- small shared helpers (structured logging, reproducible seeding)."""

from __future__ import annotations

import logging
import random

import numpy as np

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging(level: int = logging.INFO) -> None:
    """Idempotent ``logging.basicConfig`` -- safe to call from CLI commands and tests alike."""
    logging.basicConfig(level=level, format=_LOG_FORMAT)


def set_global_seed(seed: int) -> None:
    """Seed the stdlib and numpy RNGs so *simulated* traces (not real
    hardware, and not the real CNN's weights, which are fixed by the
    checkpoint) are reproducible."""
    random.seed(seed)
    np.random.seed(seed)
