from __future__ import annotations

from experiment5.models import (
    DescriptiveStats,
    EnrichedRecord,
    PUFMeasurement,
    RFMeasurement,
    VoltageCaptureRecord,
)


def _capture_record() -> VoltageCaptureRecord:
    return VoltageCaptureRecord(
        voltage_label="V5.00",
        capture_index=0,
        timestamp_ms=12345,
        voltage_v=5.0,
        current_a=0.03,
        power_w=0.15,
        energy_j=0.00015,
        device_id="ABC123",
        source="simulated",
    )


def test_voltage_capture_record_to_dict_has_expected_keys() -> None:
    record = _capture_record()
    d = record.to_dict()
    assert d["voltage_label"] == "V5.00"
    assert d["device_id"] == "ABC123"
    assert set(d) == {
        "voltage_label",
        "capture_index",
        "timestamp_ms",
        "voltage_v",
        "current_a",
        "power_w",
        "energy_j",
        "device_id",
        "source",
    }


def test_enriched_record_to_dict_combines_all_fields() -> None:
    record = _capture_record()
    rf = RFMeasurement(
        predicted_node="node1", confidence=0.98, class_probabilities={"node1": 0.98, "node2": 0.01, "node3": 0.01}
    )
    puf = PUFMeasurement(ber=0.02, key_match=True)
    enriched = EnrichedRecord(capture=record, rf=rf, puf=puf, auth_mode="FULL")

    d = enriched.to_dict()
    assert d["voltage_label"] == "V5.00"
    assert d["rf_confidence"] == 0.98
    assert d["predicted_node"] == "node1"
    assert d["ber"] == 0.02
    assert d["key_match"] is True
    assert d["auth_mode"] == "FULL"
    assert d["source"] == "simulated"


def test_descriptive_stats_is_a_plain_dataclass() -> None:
    stats = DescriptiveStats(n=1, mean=0.5, median=0.5, std=0.0, minimum=0.5, maximum=0.5, ci_low=0.5, ci_high=0.5)
    assert stats.n == 1
