"""Phase F -- original RTL-SDR RF preprocessing scripts (real captured IQ).

``rf_preprocess.py`` produced the real node1/node2/node3 spectrogram datasets
that ``experiment3`` (Phase G) trains on, and that ``authentication`` (Phase H)
reuses unmodified for live burst detection + spectrogram generation so
inference sees the exact preprocessing the CNN was trained against.
"""

from __future__ import annotations
