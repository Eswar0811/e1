"""Experiment 1 -- real-hardware SRAM-PUF characterization framework.

Captures cold-boot SRAM startup images from ESP32/Heltec boards over USB
serial, enrolls a per-device reference response via majority voting,
generates ECC-based fuzzy-extractor helper data, reconstructs a device key
from fresh noisy captures, and characterizes intra-device bit error rate
and inter-device Hamming distance. Runs hardware-free today
(``simulation.enabled: true`` in ``configs/experiment1.yaml``, which reuses
``puf_simulation``'s synthetic SRAM startup model) and against real
boards later with no change to the analysis pipeline -- see
``experiment1/README.md``.
"""

from __future__ import annotations

__version__ = "0.1.0"
