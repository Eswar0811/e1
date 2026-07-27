"""Experiment 1 -- small shared helpers (structured logging, reproducible seeding).

Bit<->byte packing and Hamming distance are deliberately *not*
reimplemented here -- they're imported from
:mod:`puf_simulation.core.math_utils`, which already provides them
(``bits_to_bytes``, ``bytes_to_bits``, ``hamming_distance``), reused
verbatim rather than duplicated.
"""

from __future__ import annotations

import logging
import random

import numpy as np

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging(level: int = logging.INFO) -> None:
    """Idempotent ``logging.basicConfig`` -- safe to call from CLI commands and tests alike.

    The task's "INFO/WARN/ERROR, not random Serial.println" convention on
    the firmware side is mirrored here on the host: every module logs
    through :func:`logging.getLogger(__name__) <logging.getLogger>` rather
    than calling ``print()``.
    """
    logging.basicConfig(level=level, format=_LOG_FORMAT)


def set_global_seed(seed: int) -> None:
    """Seed the stdlib and numpy RNGs so *simulated* captures (not real
    hardware, which is inherently non-reproducible) are reproducible."""
    random.seed(seed)
    np.random.seed(seed)
