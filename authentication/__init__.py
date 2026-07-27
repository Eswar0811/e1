"""Phase H -- live RF-aware authentication integration layer.

Wires the completed Phase A-G building blocks together so every received
LoRa packet is authenticated using both protocol information (``fog.auth``,
``fog.replay``) and RF physical-layer identity (``rf_pipeline`` IQ capture +
``experiment3`` CNN fingerprint classifier). Nothing in Phase A-G is
modified -- this package only composes those existing interfaces.
"""

from __future__ import annotations
