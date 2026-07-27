"""Experiment 2 -- per-primitive energy consumption benchmarking framework.

Measures SRAM-PUF Read, ASCON-128 Encrypt+Tag, and ECDH-P256 Key Agreement
energy/time/current/voltage/power. Runs hardware-free today
(``simulation.enabled: true`` in ``configs/experiment2.yaml``) and against
real INA219 hardware later with no change to the analysis pipeline -- see
``experiment2/README.md``.
"""

from __future__ import annotations

__version__ = "0.1.0"
