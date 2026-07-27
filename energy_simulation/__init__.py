"""EH-CLAP v3 -- Energy Harvesting, Energy-Denial & Adaptive Authentication
simulation framework (Phase E).

A high-fidelity, hardware-free simulation of energy-harvesting IoT nodes whose
authentication strength adapts to available energy. The processing pipeline --
harvesting -> storage -> consumption -> adaptive authentication -> scheduling
-> Lyapunov optimization -> analytics -> visualization -- is deliberately
data-source agnostic: when hardware arrives, only the harvesting profile and
storage/consumption calibration parameters change; every downstream module
stays untouched. See ``energy_simulation/README.md``.
"""

from __future__ import annotations

__version__ = "0.1.0"
