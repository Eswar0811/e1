from __future__ import annotations

import time

from fog.config.schema import ReplayProtectionConfig
from fog.protocol.enums import AuthResult
from fog.replay.nonce_cache import NonceCache
from fog.replay.protection import ReplayProtector
from fog.replay.sequence_cache import SequenceCache
from fog.replay.sliding_window import PerNodeSlidingWindow, SlidingWindow
from fog.tests.conftest import make_signed_packet


def test_sliding_window_accepts_in_order():
    window = SlidingWindow(window_size=8)
    assert window.check_and_update(1)
    assert window.check_and_update(2)
    assert window.check_and_update(3)


def test_sliding_window_rejects_duplicate():
    window = SlidingWindow(window_size=8)
    assert window.check_and_update(5)
    assert not window.check_and_update(5)


def test_sliding_window_rejects_too_old():
    window = SlidingWindow(window_size=4)
    assert window.check_and_update(100)
    assert not window.check_and_update(90)  # far outside the window


def test_sliding_window_accepts_out_of_order_within_window():
    window = SlidingWindow(window_size=8)
    assert window.check_and_update(10)
    assert window.check_and_update(8)  # arrived late but still in window
    assert not window.check_and_update(8)  # now a duplicate


def test_per_node_sliding_window_isolates_nodes():
    windows = PerNodeSlidingWindow(window_size=8)
    assert windows.check_and_update(1, 1)
    assert windows.check_and_update(2, 1)  # different node, same seq: fine


def test_nonce_cache_detects_duplicate():
    cache = NonceCache(max_size=16, ttl_s=100.0)
    assert cache.seen(1, b"nonceaaa") is False
    assert cache.seen(1, b"nonceaaa") is True


def test_nonce_cache_expires_old_entries():
    cache = NonceCache(max_size=16, ttl_s=1.0)
    now = time.time()
    assert cache.seen(1, b"nonceaaa", now=now) is False
    removed = cache.expire(now=now + 10.0)
    assert removed == 1
    assert len(cache) == 0


def test_nonce_cache_evicts_when_full():
    cache = NonceCache(max_size=2, ttl_s=1000.0)
    cache.seen(1, b"aaaaaaaa")
    cache.seen(1, b"bbbbbbbb")
    cache.seen(1, b"cccccccc")
    assert len(cache) == 2


def test_sequence_cache_detects_duplicate():
    cache = SequenceCache(max_size=16)
    assert cache.is_duplicate(1, 5) is False
    assert cache.is_duplicate(1, 5) is True


def test_replay_protector_accepts_fresh_packet(auth_config):
    protector = ReplayProtector(auth_config.replay)
    packet = make_signed_packet()
    result = protector.check(packet)
    assert result.ok
    assert result.result == AuthResult.AUTH_SUCCESS


def test_replay_protector_rejects_immediate_duplicate(auth_config):
    protector = ReplayProtector(auth_config.replay)
    packet = make_signed_packet()
    first = protector.check(packet)
    second = protector.check(packet)
    assert first.ok
    assert not second.ok
    assert second.result == AuthResult.AUTH_REPLAY


def test_replay_protector_rejects_stale_timestamp():
    config = ReplayProtectionConfig(max_timestamp_drift_s=5.0)
    protector = ReplayProtector(config)
    packet = make_signed_packet(timestamp=int(time.time()) - 100)
    result = protector.check(packet)
    assert result.result == AuthResult.AUTH_TIMEOUT
