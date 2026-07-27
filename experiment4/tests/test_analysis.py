from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment4 import analysis


def _write_results(path: Path, rows: list[dict]) -> None:
    pd.DataFrame(rows).to_csv(path, index=False)


def test_summarize_computes_success_rate_and_mode_share(tmp_path: Path):
    rows = [
        {"Timestamp": 1, "Node": 1, "Voltage": 4.3, "Current": 0.04, "Power": 0.18, "Mode": "FULL",
         "Latency_ms": 1.0, "Energy_uJ": 100.0, "Success": 1, "RSSI": -70, "SNR": 5, "Reason": ""},
        {"Timestamp": 2, "Node": 1, "Voltage": 4.3, "Current": 0.04, "Power": 0.18, "Mode": "FULL",
         "Latency_ms": 1.2, "Energy_uJ": 110.0, "Success": 0, "RSSI": -70, "SNR": 5, "Reason": "ASCON verification failed"},
        {"Timestamp": 3, "Node": 1, "Voltage": 3.2, "Current": 0.01, "Power": 0.03, "Mode": "LIGHT",
         "Latency_ms": 0.1, "Energy_uJ": 2.0, "Success": 1, "RSSI": -80, "SNR": 3, "Reason": ""},
    ]
    csv_path = tmp_path / "results.csv"
    _write_results(csv_path, rows)

    summaries = analysis.summarize(analysis.load_results(csv_path))
    by_mode = {s.mode: s for s in summaries}

    assert by_mode["FULL"].packet_count == 2
    assert by_mode["FULL"].success_count == 1
    assert by_mode["FULL"].success_rate == 0.5
    assert by_mode["LIGHT"].success_rate == 1.0
    assert by_mode["FULL"].mode_share == 2 / 3


def test_dropped_packets_excluded_from_success_rate_but_counted_in_pdr(tmp_path: Path):
    rows = [
        {"Timestamp": 1, "Node": 1, "Voltage": 4.3, "Current": 0.04, "Power": 0.18, "Mode": "NORMAL",
         "Latency_ms": 1.0, "Energy_uJ": 10.0, "Success": 1, "RSSI": -70, "SNR": 5, "Reason": ""},
        {"Timestamp": 2, "Node": 1, "Voltage": 4.3, "Current": 0.04, "Power": 0.18, "Mode": "NORMAL",
         "Latency_ms": 0.0, "Energy_uJ": 10.0, "Success": 0, "RSSI": float("nan"), "SNR": float("nan"),
         "Reason": "dropped_on_link"},
    ]
    csv_path = tmp_path / "results.csv"
    _write_results(csv_path, rows)

    summaries = analysis.summarize(analysis.load_results(csv_path))
    normal = next(s for s in summaries if s.mode == "NORMAL")

    assert normal.packet_count == 2
    assert normal.packet_delivery_ratio == 0.5
    assert normal.success_rate == 1.0  # 1/1 delivered, drop excluded


def test_false_acceptance_and_rejection_rates(tmp_path: Path):
    rows = [
        {"Timestamp": 1, "Node": 1, "Voltage": 4.3, "Current": 0.04, "Power": 0.18, "Mode": "LIGHT",
         "Latency_ms": 0.1, "Energy_uJ": 2.0, "Success": 1, "RSSI": -70, "SNR": 5,
         "Reason": "FALSE_ACCEPT: "},
        {"Timestamp": 2, "Node": 1, "Voltage": 4.3, "Current": 0.04, "Power": 0.18, "Mode": "FULL",
         "Latency_ms": 0.1, "Energy_uJ": 2.0, "Success": 0, "RSSI": -70, "SNR": 5,
         "Reason": "forged (correctly rejected): ASCON verification failed"},
        {"Timestamp": 3, "Node": 1, "Voltage": 4.3, "Current": 0.04, "Power": 0.18, "Mode": "FULL",
         "Latency_ms": 0.1, "Energy_uJ": 2.0, "Success": 0, "RSSI": -70, "SNR": 5, "Reason": "some legit failure"},
    ]
    csv_path = tmp_path / "results.csv"
    _write_results(csv_path, rows)

    summaries = analysis.summarize(analysis.load_results(csv_path))
    by_mode = {s.mode: s for s in summaries}

    assert by_mode["LIGHT"].false_acceptance_rate == 1.0
    assert by_mode["FULL"].false_acceptance_rate == 0.0
    assert by_mode["FULL"].false_rejection_rate == 1.0  # the one legitimate packet failed


def test_write_summary_creates_csv_with_expected_columns(tmp_path: Path):
    rows = [
        {"Timestamp": 1, "Node": 1, "Voltage": 4.3, "Current": 0.04, "Power": 0.18, "Mode": "FULL",
         "Latency_ms": 1.0, "Energy_uJ": 100.0, "Success": 1, "RSSI": -70, "SNR": 5, "Reason": ""},
    ]
    results_csv = tmp_path / "results.csv"
    summary_csv = tmp_path / "summary.csv"
    _write_results(results_csv, rows)

    analysis.analyze(results_csv, summary_csv)

    written = pd.read_csv(summary_csv)
    assert list(written.columns) == list(analysis._SUMMARY_FIELDS)
    assert len(written) == 1
