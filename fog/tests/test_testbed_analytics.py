"""Tests for fog.testbed.analytics.TestbedAnalytics."""

from __future__ import annotations

from fog.testbed.analytics import TestbedAnalytics


def _event(**overrides) -> dict:
    base = dict(
        id=1,
        run_id="r1",
        node_id=1,
        packet_kind="normal",
        sent_at=0.0,
        arrival_at=0.01,
        delivered=True,
        drop_reason=None,
        corrupted=False,
        duplicate=False,
        out_of_order=False,
        delay_ms=10.0,
        packet_size=64,
        auth_result="AUTH_SUCCESS",
        auth_reason="",
        ground_truth_attack=None,
        energy=90.0,
        latency_ms=0.5,
    )
    base.update(overrides)
    return base


def test_empty_events_produce_zeroed_metrics():
    analytics = TestbedAnalytics([])
    assert analytics.is_empty
    assert analytics.packet_delivery_ratio() == 0.0
    assert analytics.auth_success_rate() == 0.0
    assert analytics.replay_detection_rate() == 0.0
    detection = analytics.detection_metrics()
    assert (
        detection.true_positives,
        detection.false_negatives,
        detection.true_negatives,
        detection.false_positives,
    ) == (0, 0, 0, 0)


def test_packet_delivery_ratio_excludes_duplicate_rows_from_denominator():
    events = [
        _event(id=1, delivered=True, duplicate=False),
        _event(id=2, delivered=True, duplicate=True),  # the extra copy of event 1, not a new transmission
        _event(id=3, delivered=False, duplicate=False, drop_reason="channel_loss"),
    ]
    analytics = TestbedAnalytics(events)
    # 2 real transmissions (id 1, 3), 1 delivered -> PDR = 0.5
    assert analytics.packet_delivery_ratio() == 0.5


def test_auth_success_rate_includes_duplicates():
    events = [
        _event(id=1, auth_result="AUTH_SUCCESS"),
        _event(id=2, duplicate=True, auth_result="AUTH_REPLAY"),
    ]
    analytics = TestbedAnalytics(events)
    assert analytics.auth_success_rate() == 0.5


def test_replay_detection_rate_only_considers_replay_ground_truth():
    events = [
        _event(id=1, ground_truth_attack="replay", auth_result="AUTH_REPLAY"),
        _event(id=2, ground_truth_attack="replay", auth_result="AUTH_SUCCESS"),  # missed
        _event(id=3, ground_truth_attack="corrupted", auth_result="AUTH_BAD_PACKET"),
    ]
    analytics = TestbedAnalytics(events)
    assert analytics.replay_detection_rate() == 0.5


def test_detection_metrics_confusion_matrix():
    events = [
        _event(id=1, ground_truth_attack="corrupted", auth_result="AUTH_BAD_PACKET"),  # TP
        _event(id=2, ground_truth_attack="tampered", auth_result="AUTH_SUCCESS"),  # FN (missed attack)
        _event(id=3, ground_truth_attack=None, auth_result="AUTH_SUCCESS"),  # TN
        _event(id=4, ground_truth_attack=None, auth_result="AUTH_REPLAY"),  # FP (benign rejected)
    ]
    analytics = TestbedAnalytics(events)
    detection = analytics.detection_metrics()
    assert (
        detection.true_positives,
        detection.false_negatives,
        detection.true_negatives,
        detection.false_positives,
    ) == (1, 1, 1, 1)
    assert detection.precision == 0.5
    assert detection.recall == 0.5


def test_latency_stats_reports_percentiles():
    events = [_event(id=i, latency_ms=float(i)) for i in range(1, 101)]
    analytics = TestbedAnalytics(events)
    stats = analytics.latency_stats()
    assert stats["mean"] == 50.5
    assert stats["max"] == 100.0
    assert stats["p50"] > 0


def test_packet_loss_by_reason_only_counts_dropped():
    events = [
        _event(id=1, delivered=False, drop_reason="channel_loss"),
        _event(id=2, delivered=False, drop_reason="channel_loss"),
        _event(id=3, delivered=True, drop_reason=None),
    ]
    analytics = TestbedAnalytics(events)
    counts = analytics.packet_loss_by_reason()
    assert counts["channel_loss"] == 2


def test_node_activity_per_node_breakdown():
    events = [
        _event(id=1, node_id=1, delivered=True, auth_result="AUTH_SUCCESS"),
        _event(id=2, node_id=1, delivered=False, drop_reason="channel_loss"),
        _event(id=3, node_id=2, delivered=True, auth_result="AUTH_FAIL"),
    ]
    analytics = TestbedAnalytics(events)
    activity = analytics.node_activity()
    node1 = activity[activity["node_id"] == 1].iloc[0]
    node2 = activity[activity["node_id"] == 2].iloc[0]
    assert node1["sent"] == 2
    assert node1["delivered"] == 1
    assert node1["auth_success"] == 1
    assert node2["auth_success"] == 0


def test_histogram_and_cdf_shapes():
    events = [_event(id=i, latency_ms=float(i % 10)) for i in range(50)]
    analytics = TestbedAnalytics(events)
    counts, edges = analytics.histogram("latency_ms", bins=5)
    assert len(counts) == 5
    assert len(edges) == 6

    x, y = analytics.cdf("latency_ms")
    assert len(x) == len(y) == 50
    assert y[-1] == 1.0
    assert (y == sorted(y)).all()


def test_summary_table_has_expected_keys():
    analytics = TestbedAnalytics([_event(id=1)])
    summary = analytics.summary_table()
    for key in (
        "total_transmissions",
        "total_events",
        "packet_delivery_ratio",
        "auth_success_rate",
        "replay_detection_rate",
        "detection_precision",
        "detection_recall",
        "detection_f1",
        "detection_accuracy",
        "latency_ms",
        "packet_loss_by_reason",
        "packet_kind_breakdown",
        "auth_result_breakdown",
    ):
        assert key in summary
