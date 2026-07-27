#!/usr/bin/env python3
"""Quick pass/fail signal-quality check for a short test RTL-SDR capture,
before committing to a full multi-minute recording session.

Reuses ``read_iq_file``/``block_energy``/``detect_bursts`` from
``rf_preprocess.py`` unmodified (same as ``diagnose_captures.py``) but skips
plot generation, so it runs fast enough to use interactively between test
shots while tuning gain/antenna/placement. Read-only: never writes or
modifies any capture file.

Verdict thresholds are calibrated against
``rf_capture_audit_node1_node2/report.md``: node1's validated-clean capture
sits at ~39 dB median SNR / ~230-300 kHz occupied bandwidth; the node2
capture that audit failed sat at ~0 dB / ~1970 kHz (full 2 MHz Nyquist band
-- the signature of broadband noise, not a narrowband LoRa chirp).

Run:
    .venv/bin/python -m ehclap_rf_original.check_capture_quality --iq path/to/test.iq --node 2
    .venv/bin/python -m ehclap_rf_original.check_capture_quality --iq path/to/test.iq --tx-log path/to/test_tx.csv --node 2
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ehclap_rf_original.diagnose_captures import DEFAULT_MIN_GAP_MS, DEFAULT_THRESHOLD_MAD  # noqa: E402
from ehclap_rf_original.rf_preprocess import block_energy, detect_bursts, read_iq_file  # noqa: E402

# Pass/marginal/fail bands, from the node1 (clean) vs node2 (noise) reference
# in rf_capture_audit_node1_node2/report.md.
SNR_PASS_DB = 15.0
SNR_FAIL_DB = 3.0
BW_PASS_KHZ = 500.0
BW_FAIL_KHZ = 1500.0


def check_iq_integrity(iq_path: Path) -> dict:
    raw = np.fromfile(iq_path, dtype=np.uint8)
    if len(raw) < 2:
        raise ValueError(f"File too small or empty: {iq_path}")
    if len(raw) % 2 == 1:
        raw = raw[:-1]
    i = raw[0::2].astype(np.float32)
    q = raw[1::2].astype(np.float32)
    clip_frac = float(np.mean((raw == 0) | (raw == 255)))
    dc_i = float(np.mean((i - 127.5) / 127.5))
    dc_q = float(np.mean((q - 127.5) / 127.5))
    return {
        "n_samples": len(raw) // 2,
        "clip_frac": clip_frac,
        "dc_offset": (dc_i, dc_q),
    }


def check_tx_log(tx_log_path: Path) -> dict:
    rows = list(csv.DictReader(tx_log_path.open(newline="")))
    if not rows:
        raise ValueError(f"No rows in {tx_log_path}")
    ts = [float(r["Timestamp_ms"]) for r in rows]
    intervals = np.diff(ts) if len(ts) > 1 else np.array([])
    return {
        "n_rows": len(rows),
        "header": list(rows[0].keys()),
        "cadence_ms": (float(np.median(intervals)), float(np.min(intervals)), float(np.max(intervals)))
        if len(intervals)
        else None,
    }


def occupied_bandwidth_khz(seg: np.ndarray, sample_rate: float) -> float:
    spec = np.abs(np.fft.fftshift(np.fft.fft(seg * np.hanning(len(seg))))) ** 2
    freqs = np.fft.fftshift(np.fft.fftfreq(len(seg), d=1 / sample_rate))
    cs = np.cumsum(spec)
    cs /= cs[-1]
    lo = freqs[np.searchsorted(cs, 0.005)]
    hi = freqs[np.searchsorted(cs, 0.995)]
    return float(hi - lo) / 1000.0


def verdict(label: str, value: float, pass_at: float, fail_at: float, higher_is_better: bool) -> str:
    good = value >= pass_at if higher_is_better else value <= pass_at
    bad = value <= fail_at if higher_is_better else value >= fail_at
    if good:
        return f"PASS ({label}={value:.2f})"
    if bad:
        return f"FAIL ({label}={value:.2f})"
    return f"MARGINAL ({label}={value:.2f})"


def main() -> None:
    parser = argparse.ArgumentParser(description="Quick signal-quality check for a test RTL-SDR capture")
    parser.add_argument("--iq", required=True, type=Path, help="Path to .iq capture")
    parser.add_argument("--tx-log", type=Path, default=None, help="Optional path to matching tx.csv telemetry log")
    parser.add_argument("--node", type=int, choices=(1, 2, 3), default=None, help="Use this node's default detector settings")
    parser.add_argument("--sample-rate", type=float, default=2_000_000.0)
    parser.add_argument("--block-size", type=int, default=4096)
    parser.add_argument("--threshold-mad", type=float, default=None, help="Override node default")
    parser.add_argument("--min-gap-ms", type=float, default=None, help="Override node default")
    args = parser.parse_args()

    threshold_mad = args.threshold_mad
    min_gap_ms = args.min_gap_ms
    if threshold_mad is None:
        threshold_mad = DEFAULT_THRESHOLD_MAD.get(args.node, 6.0)
    if min_gap_ms is None:
        min_gap_ms = DEFAULT_MIN_GAP_MS.get(args.node, 120.0)

    print(f"=== {args.iq} ===")
    integrity = check_iq_integrity(args.iq)
    duration_s = integrity["n_samples"] / args.sample_rate
    print(f"samples={integrity['n_samples']:,}  duration={duration_s:.1f}s  clipping={integrity['clip_frac']*100:.3f}%  "
          f"DC offset={integrity['dc_offset'][0]:.4f},{integrity['dc_offset'][1]:.4f}")

    expected = None
    if args.tx_log is not None:
        tx = check_tx_log(args.tx_log)
        expected = tx["n_rows"]
        print(f"\ntx.csv: {tx['n_rows']} rows, header={tx['header']}")
        if tx["cadence_ms"]:
            print(f"TX cadence (median/min/max ms): {tx['cadence_ms'][0]:.1f} / {tx['cadence_ms'][1]:.1f} / {tx['cadence_ms'][2]:.1f}")

    print(f"\nLoading IQ (threshold_mad={threshold_mad}, min_gap_ms={min_gap_ms})...")
    iq = read_iq_file(args.iq)
    e = block_energy(iq, args.block_size)
    noise_floor_power = float(np.median(e))

    try:
        bursts = detect_bursts(
            iq, sample_rate=args.sample_rate, block_size=args.block_size,
            threshold_mad=threshold_mad, min_gap_ms=min_gap_ms,
        )
    except RuntimeError as exc:
        print(f"\nNo bursts detected: {exc}")
        print("\nVERDICT: FAIL -- no signal above the energy threshold at all.")
        return

    ratio_str = f" (expected {expected}, ratio {len(bursts)/expected:.2f})" if expected else ""
    print(f"Detected bursts: {len(bursts)}{ratio_str}")

    snr_db, bw_khz = [], []
    for b in bursts:
        seg = iq[b["start_sample"]:b["end_sample"]]
        if seg.shape[0] == 0:
            continue
        p = float(np.mean(np.abs(seg) ** 2))
        snr_db.append(10 * np.log10(max(p, 1e-20) / max(noise_floor_power, 1e-20)))
        bw_khz.append(occupied_bandwidth_khz(seg, args.sample_rate))
    snr_db = np.array(snr_db)
    bw_khz = np.array(bw_khz)

    snr_median = float(np.median(snr_db))
    bw_median = float(np.median(bw_khz))
    print(f"\nSNR dB: mean={snr_db.mean():.2f} median={snr_median:.2f} min={snr_db.min():.2f} max={snr_db.max():.2f}")
    print(f"Occupied BW (99%) kHz: mean={bw_khz.mean():.1f} median={bw_median:.1f}  (full Nyquist={args.sample_rate/1e3:.0f}kHz)")

    snr_v = verdict("median SNR", snr_median, SNR_PASS_DB, SNR_FAIL_DB, higher_is_better=True)
    bw_v = verdict("median BW kHz", bw_median, BW_PASS_KHZ, BW_FAIL_KHZ, higher_is_better=False)
    overall = "FAIL"
    if snr_v.startswith("PASS") and bw_v.startswith("PASS"):
        overall = "PASS"
    elif snr_v.startswith("FAIL") or bw_v.startswith("FAIL"):
        overall = "FAIL"
    else:
        overall = "MARGINAL"

    print(f"\nSNR check:        {snr_v}  (pass >= {SNR_PASS_DB}dB, fail <= {SNR_FAIL_DB}dB)")
    print(f"Bandwidth check:  {bw_v}  (pass <= {BW_PASS_KHZ}kHz, fail >= {BW_FAIL_KHZ}kHz)")
    print(f"\nVERDICT: {overall}")
    if overall == "PASS":
        print("Signal is narrowband and well above the noise floor -- safe to proceed with a full capture.")
    elif overall == "MARGINAL":
        print("Improved but not clean yet -- try more gain / closer placement / better antenna contact before a full run.")
    else:
        print("Still noise-dominated (wide-band, ~0dB SNR) -- do not run a full capture yet. "
              "Check RTL-SDR gain, antenna connections, and TX/RX distance first.")


if __name__ == "__main__":
    main()
