"""EH-CLAP v3 -- Experiment 4 (Energy-Adaptive Authentication).

Authentication complexity (FULL / NORMAL / LIGHT) switches automatically
with harvested-energy availability (bus voltage). Reuses the existing
Sender -> Gateway -> Fog architecture, ``fog.protocol``/``fog.replay``
wire format and replay protection, and ``puf_simulation``'s real
enrollment/reconstruction engines -- see experiment4/README.md.
"""
