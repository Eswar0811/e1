from __future__ import annotations

from authentication.config import ReplayDetectorConfig
from authentication.replay_detector import ReplayDetector
from tests.conftest import make_signed_packet


def test_first_sighting_is_not_a_replay() -> None:
    detector = ReplayDetector()
    outcome = detector.check(make_signed_packet(sequence_number=1, timestamp=1000), now=1000.0)
    assert outcome.ok
    assert not outcome.is_replay


def test_exact_duplicate_packet_id_is_a_replay() -> None:
    detector = ReplayDetector()
    packet = make_signed_packet(sequence_number=1, timestamp=1000)
    detector.check(packet, now=1000.0)
    outcome = detector.check(packet, now=1000.5)
    assert outcome.is_replay
    assert "duplicate packet id" in outcome.reason


def test_repeated_timestamp_with_different_sequence_is_flagged() -> None:
    detector = ReplayDetector()
    detector.check(make_signed_packet(sequence_number=1, timestamp=1000), now=1000.0)
    outcome = detector.check(make_signed_packet(sequence_number=2, timestamp=1000), now=1000.2)
    assert outcome.is_replay
    assert "repeated timestamp" in outcome.reason


def test_different_node_same_timestamp_is_not_flagged() -> None:
    detector = ReplayDetector()
    detector.check(make_signed_packet(node_id=1, sequence_number=1, timestamp=1000), now=1000.0)
    outcome = detector.check(make_signed_packet(node_id=2, sequence_number=1, timestamp=1000), now=1000.0)
    assert outcome.ok


def test_entries_expire_after_timeout() -> None:
    detector = ReplayDetector(ReplayDetectorConfig(timeout_s=5.0))
    packet = make_signed_packet(sequence_number=1, timestamp=1000)
    detector.check(packet, now=1000.0)
    outcome = detector.check(packet, now=1010.0)  # 10s later, past the 5s timeout
    assert outcome.ok


def test_reset_clears_state() -> None:
    detector = ReplayDetector()
    packet = make_signed_packet(sequence_number=1, timestamp=1000)
    detector.check(packet, now=1000.0)
    detector.reset()
    outcome = detector.check(packet, now=1000.1)
    assert outcome.ok
    assert detector.stats == {"tracked_ids": 1, "tracked_timestamps": 1}


def test_max_entries_prunes_oldest() -> None:
    detector = ReplayDetector(ReplayDetectorConfig(timeout_s=10_000.0, max_entries=2))
    detector.check(make_signed_packet(sequence_number=1, timestamp=1000), now=1000.0)
    detector.check(make_signed_packet(sequence_number=2, timestamp=1001), now=1001.0)
    detector.check(make_signed_packet(sequence_number=3, timestamp=1002), now=1002.0)
    assert detector.stats["tracked_ids"] <= 2
