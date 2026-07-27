"""RF Pipeline — RTL-SDR processing and RF fingerprinting framework for EH-CLAP v3 (Phase F).

Data-source agnostic: every stage from IQ ingestion through CNN inference is
written against :class:`rf_pipeline.io.base.IQSource`. Swapping simulated or
public IQ recordings for real RTL-SDR captures requires changing only the
active source in ``config/config.yaml`` — see ``rf_pipeline/docs/architecture.md``.
"""

from __future__ import annotations

__version__ = "0.1.0"
