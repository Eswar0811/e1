"""Experiment 5 -- Anchor Stability vs Supply Voltage.

Studies how the authentication anchor (SRAM-PUF response + RF fingerprint
confidence) degrades as supply voltage drops, and derives the adaptive
authentication thresholds (``FULL``/``NORMAL``/``LIGHT``) an energy-aware
deployment would switch between.

This package never reimplements PUF bit-error-rate or CNN inference: it
calls straight into ``experiment1`` (SRAM-PUF reference/BER/reconstruction)
and ``experiment3`` (RF fingerprint CNN confidence) for those, and adds
only what's specific to Experiment 5 -- the voltage sweep, the
statistical threshold derivation, and the adaptive decision policy. See
``experiment5/README.md``.
"""

from __future__ import annotations

__version__ = "0.1.0"
