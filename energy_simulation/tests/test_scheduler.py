from __future__ import annotations

import numpy as np

from energy_simulation.config.schema import TrafficConfig
from energy_simulation.core.models import Packet, PacketPriority
from energy_simulation.scheduler.scheduler import PacketScheduler


def _sched(**kw) -> PacketScheduler:
    return PacketScheduler(0, TrafficConfig.model_validate(kw), np.random.default_rng(1))


def test_generate_enqueues_packets():
    s = _sched(packets_per_sense=3.0)
    made = s.generate(0.0)
    assert made == len(s)
    assert s.created_count == made


def test_peek_prefers_high_priority():
    s = _sched(packets_per_sense=0.0)
    s.enqueue(Packet(0, 0, PacketPriority.LOW, created_s=0.0))
    s.enqueue(Packet(1, 0, PacketPriority.HIGH, created_s=5.0))
    assert s.peek().priority is PacketPriority.HIGH


def test_peek_prefers_oldest_within_priority():
    s = _sched(packets_per_sense=0.0)
    s.enqueue(Packet(0, 0, PacketPriority.NORMAL, created_s=10.0))
    s.enqueue(Packet(1, 0, PacketPriority.NORMAL, created_s=2.0))
    assert s.peek().packet_id == 1


def test_pop_removes_packet():
    s = _sched(packets_per_sense=0.0)
    p = Packet(0, 0, PacketPriority.NORMAL, created_s=0.0)
    s.enqueue(p)
    s.pop(p)
    assert len(s) == 0
    assert s.peek() is None


def test_postpone_increments_counter():
    s = _sched(packets_per_sense=0.0)
    p = Packet(0, 0, PacketPriority.LOW, created_s=0.0)
    s.enqueue(p)
    s.postpone(p)
    assert p.postpone_count == 1
    assert len(s) == 1  # stays queued


def test_burst_increases_count():
    s = _sched(packets_per_sense=0.0, burst_probability=1.0, burst_size=5)
    made = s.generate(0.0)
    assert made >= 5


def test_packet_latency_and_delivered_flag():
    p = Packet(0, 0, PacketPriority.NORMAL, created_s=10.0)
    assert p.delivered is False
    assert p.latency_s() is None
    p.transmitted_s = 25.0
    assert p.delivered is True
    assert p.latency_s() == 15.0
