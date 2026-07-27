"""Experiment 4 -- 24-hour battery/solar-driven adaptive-authentication
deployment simulation (``ehclap-exp4 simulate-24h``).

Distinct from :mod:`experiment4.analysis_full` (``analyze-full``), which
evaluates a *static* run of fixed-size FULL/NORMAL/LIGHT blocks
(:mod:`experiment4.runner`). This package instead time-steps a full 24h day
at ``sim24h.config.Sim24hConfig.resolution_s`` resolution, with each sensor
node's own harvested/consumed energy driving which mode
:class:`experiment4.mode_selector.ModeSelector` picks moment to moment --
the "long-term deployment behavior" figure this project's paper needs.

Every module here reuses, rather than reimplements: the real fog
authentication pipeline (:mod:`experiment4.runner`,
:mod:`experiment4.auth_engine`, :mod:`experiment4.gateway`), the real
Experiment 2 hardware measurements
(:mod:`experiment4.crypto.experiment2_energy`), and the project's existing
battery/supercap and solar-harvesting models
(:mod:`energy_simulation.storage.models`,
:mod:`energy_simulation.harvesting.models`).
"""

from __future__ import annotations
