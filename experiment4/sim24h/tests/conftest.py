"""Shared fixtures for sim24h's tests: a fast-enrolling PUF config (mirrors
``experiment4/tests/test_runner.py``'s ``small_config``) so unit tests don't
pay the cost of the default 1024-byte/20-boot enrollment.
"""

from __future__ import annotations

import pytest

from experiment4.config import load_experiment4_config


@pytest.fixture
def small_config():
    cfg = load_experiment4_config()
    cfg.run.node_ids = [1, 2, 3]
    cfg.puf.synthetic.memory_size_bytes = 256
    cfg.puf.enrollment.boot_count = 8
    cfg.puf.ecc.secret_length_bits = 64
    return cfg
