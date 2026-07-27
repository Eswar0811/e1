#!/usr/bin/env python3
"""RF capture diagnostics (Phase F support tooling) -- never modifies rf_preprocess.py.

Investigates *why* ``rf_preprocess.py``'s burst detector over/under-counts
packets relative to each node's TX telemetry log (``node<N>_tx.csv``).
``read_iq_file``/``block_energy``/``detect_bursts`` are imported unmodified
from ``rf_preprocess.py``; this module only adds analysis on top.

Per node, writes to ``ehclap_rf_original/diagnostics/node<N>/``:

  - power_vs_time.png        full-capture power envelope, detected bursts
                              shaded, TX-log expected count annotated
  - waterfall.png             decimated STFT spectrogram over the whole
                              capture (full resolution would be gigapixels)
  - burst_duration_hist.png  histogram of each burst's *raw* above-threshold
                              energy span -- NOT ``detect_bursts``'s fixed
                              ``window_ms`` extraction window, which is a
                              constant by construction and so uninformative
                              on its own
  - snr_hist.png              per-burst SNR vs. the capture's noise floor
  - cfo_hist.png               per-burst carrier-frequency-offset estimate
                              (reuses ``rf_pipeline.preprocessing.frequency_correction``)
  - diagnostics.json          every number above + the TX-log comparison

Run:
    .venv/bin/python -m ehclap_rf_original.diagnose_captures --node 1
    .venv/bin/python -m ehclap_rf_original.diagnose_captures --all
"""

from __future__ import annotations

import argparse
import csv
import gc
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ehclap_rf_original.rf_preprocess import block_energy, detect_bursts, read_iq_file  # noqa: E402
from rf_pipeline.preprocessing.frequency_correction import estimate_cfo_hz  # noqa: E402

# Representative ISM-band center frequency for CFO ppm->Hz conversion only --
# RTL-SDR captures are already baseband, so the *absolute* RF frequency
# doesn't affect the estimate, only how wide a search band a given ppm
# tolerance covers (see estimate_cfo_hz's docstring).
_REPRESENTATIVE_CENTER_FREQ_HZ = 433_000_000.0

# Per-node default detector settings, validated against each node's TX log
# (see ehclap_rf_original/diagnostics/*/diagnostics.json):
#
# - node1: real, strong (~45 dB SNR) sustained ~85ms bursts at a clean
#   ~1119ms cadence. rf_preprocess.py's default threshold_mad=8.0 finds all
#   of them correctly, but its default min_gap_ms=120 doesn't merge a
#   handful of fragmentation episodes (brief energy dips mid-burst re-cross
#   the threshold as separate blocks), causing 242 detections vs. 179
#   logged TX events. Bumping min_gap_ms to 650 -- safely above the
#   observed fragment gaps (<310ms) and safely below the real inter-packet
#   gap (~1118ms) -- merges exactly the fragments: 179 detections, an exact
#   match. threshold_mad is left at the rf_preprocess.py default (8.0).
# - node2/node3: both capture sessions (Jul21 *and* Jul22) show the signal
#   never clearly rising above the noise floor the way node1's does (at
#   best ~1-8 dB above a -42 dB floor, vs. node1's sustained ~45 dB) --
#   a receive-chain/antenna/distance issue specific to these two nodes, not
#   a detector-tuning problem. threshold_mad=6.0 was the best empirical
#   compromise (8.0 under-detects further; 4.0 floods with 400+ detections
#   that are almost certainly noise, not packets) but no parameter choice
#   recovers anything close to the ~181/182 logged TX events, because the
#   signal genuinely isn't distinguishable from noise at that level in this
#   data. Fixing this requires re-capturing node2/node3 with adequate gain
#   / antenna placement, not further software tuning.
DEFAULT_THRESHOLD_MAD = {1: 8.0, 2: 6.0, 3: 6.0}
DEFAULT_MIN_GAP_MS = {1: 650.0, 2: 120.0, 3: 120.0}


def _raw_energy_groups(
    iq: np.ndarray,
    sample_rate: float,
    block_size: int,
    threshold_mad: float,
    min_gap_ms: float,
) -> tuple[list[tuple[int, int]], float, np.ndarray]:
    """Mirrors ``detect_bursts``'s threshold + grouping + merge logic exactly,
    but returns the *raw* merged block spans instead of the final
    fixed-``window_ms`` extraction window -- ``detect_bursts`` doesn't
    expose this, and it's what a burst-duration/over-detection diagnosis
    actually needs. Returns ``(groups_in_blocks, noise_floor_power, block_energy)``.
    """
    e = block_energy(iq, block_size)
    med = np.median(e)
    mad = np.median(np.abs(e - med)) + 1e-12
    threshold = med + threshold_mad * mad

    above = np.where(e > threshold)[0]
    if len(above) == 0:
        return [], float(med), e

    groups = []
    start = above[0]
    prev = above[0]
    for idx in above[1:]:
        if idx == prev + 1:
            prev = idx
        else:
            groups.append((start, prev))
            start = idx
            prev = idx
    groups.append((start, prev))

    min_gap_blocks = max(1, int((min_gap_ms / 1000.0) * sample_rate / block_size))
    merged = []
    cur_start, cur_end = groups[0]
    for g0, g1 in groups[1:]:
        if g0 - cur_end <= min_gap_blocks:
            cur_end = g1
        else:
            merged.append((cur_start, cur_end))
            cur_start, cur_end = g0, g1
    merged.append((cur_start, cur_end))

    return merged, float(med), e


def _read_tx_log(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def _decimated_waterfall(iq: np.ndarray, nperseg: int = 4096, target_time_bins: int = 1500) -> np.ndarray:
    """Coarse full-capture spectrogram: one FFT frame every ``len(iq) // target_time_bins``
    samples (a decimated STFT), since a full-resolution STFT of a
    250-430s / 2 MHz capture would be hundreds of thousands of columns.
    """
    n = iq.shape[0]
    stride = max(nperseg, n // target_time_bins)
    num_frames = (n - nperseg) // stride + 1
    window = np.hanning(nperseg)

    frames = np.empty((num_frames, nperseg), dtype=np.complex64)
    for i in range(num_frames):
        start = i * stride
        frames[i] = iq[start : start + nperseg] * window

    spectrum = np.fft.fftshift(np.fft.fft(frames, axis=1), axes=1)
    return np.abs(spectrum).T  # (freq, time)


def analyze_node(
    node_id: int,
    iq_path: Path,
    tx_log_path: Path,
    out_dir: Path,
    sample_rate: float = 2_000_000.0,
    block_size: int = 4096,
    threshold_mad: float | None = None,
    min_gap_ms: float | None = None,
    pad_ms: float = 30.0,
    window_ms: float = 120.0,
) -> dict:
    threshold_mad = DEFAULT_THRESHOLD_MAD[node_id] if threshold_mad is None else threshold_mad
    min_gap_ms = DEFAULT_MIN_GAP_MS[node_id] if min_gap_ms is None else min_gap_ms
    out_dir.mkdir(parents=True, exist_ok=True)

    tx_rows = _read_tx_log(tx_log_path)
    expected_count = len(tx_rows)
    tx_timestamps_ms = [float(r["Timestamp_ms"]) for r in tx_rows]
    tx_intervals_ms = np.diff(tx_timestamps_ms)
    median_tx_interval_ms = float(np.median(tx_intervals_ms)) if len(tx_intervals_ms) else float("nan")

    print(f"[node{node_id}] loading {iq_path} ...")
    iq = read_iq_file(iq_path)
    duration_s = iq.shape[0] / sample_rate
    print(f"[node{node_id}] {iq.shape[0]:,} samples ({duration_s:.1f}s @ {sample_rate / 1e6:.2f} Msps)")

    groups, noise_floor_power, block_e = _raw_energy_groups(iq, sample_rate, block_size, threshold_mad, min_gap_ms)
    bursts = detect_bursts(
        iq,
        sample_rate=sample_rate,
        block_size=block_size,
        threshold_mad=threshold_mad,
        min_gap_ms=min_gap_ms,
        pad_ms=pad_ms,
        window_ms=window_ms,
    )
    assert len(groups) == len(bursts), "raw-group / detect_bursts count mismatch -- merge logic diverged"

    raw_span_ms = [(g1 - g0 + 1) * block_size / sample_rate * 1000.0 for g0, g1 in groups]
    centers_s = np.array([b["center_sample"] for b in bursts]) / sample_rate
    inter_burst_ms = np.diff(np.sort(centers_s)) * 1000.0

    possible_splits = int(np.sum(inter_burst_ms < 0.5 * median_tx_interval_ms)) if len(inter_burst_ms) else 0

    snr_db = []
    cfo_hz = []
    for b in bursts:
        seg = iq[b["start_sample"] : b["end_sample"]]
        if seg.shape[0] == 0:
            continue
        signal_power = float(np.mean(np.abs(seg) ** 2))
        snr_db.append(10.0 * np.log10(max(signal_power, 1e-20) / max(noise_floor_power, 1e-20)))
        fft_size = min(4096, seg.shape[0])
        cfo_hz.append(
            estimate_cfo_hz(seg, sample_rate, _REPRESENTATIVE_CENTER_FREQ_HZ, max_search_ppm=100.0, fft_size=fft_size)
        )

    # --- power vs. time, bursts overlaid ---
    overview_block = max(1, int(sample_rate * 0.005))  # 5 ms
    overview_e = block_energy(iq, overview_block)
    overview_t = np.arange(overview_e.shape[0]) * overview_block / sample_rate
    fig, ax = plt.subplots(figsize=(14, 4))
    ax.plot(overview_t, 10 * np.log10(overview_e + 1e-12), linewidth=0.4, color="#2a78d6")
    for b in bursts:
        ax.axvspan(b["start_sample"] / sample_rate, b["end_sample"] / sample_rate, color="#e34948", alpha=0.25)
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Power (dB)")
    ax.set_title(
        f"node{node_id}: power vs time -- {len(bursts)} detected bursts vs {expected_count} logged TX "
        f"(threshold_mad={threshold_mad})"
    )
    fig.tight_layout()
    fig.savefig(out_dir / "power_vs_time.png", dpi=150)
    plt.close(fig)

    # --- zoomed-in power vs time (first 15s -- individual bursts are
    # indistinguishable at full-capture zoom given ~1s inter-packet spacing) ---
    zoom_s = min(15.0, duration_s)
    zoom_mask = overview_t <= zoom_s
    fig, ax = plt.subplots(figsize=(14, 4))
    ax.plot(overview_t[zoom_mask], 10 * np.log10(overview_e[zoom_mask] + 1e-12), linewidth=0.8, color="#2a78d6")
    for b in bursts:
        if b["start_sample"] / sample_rate > zoom_s:
            continue
        ax.axvspan(b["start_sample"] / sample_rate, b["end_sample"] / sample_rate, color="#e34948", alpha=0.3)
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Power (dB)")
    ax.set_title(f"node{node_id}: power vs time, first {zoom_s:.0f}s (zoomed)")
    fig.tight_layout()
    fig.savefig(out_dir / "power_vs_time_zoom.png", dpi=150)
    plt.close(fig)

    # --- waterfall ---
    wf = _decimated_waterfall(iq)
    fig, ax = plt.subplots(figsize=(14, 5))
    ax.imshow(
        20 * np.log10(wf + 1e-6),
        aspect="auto",
        origin="lower",
        cmap="viridis",
        extent=(0, duration_s, -sample_rate / 2e6, sample_rate / 2e6),
    )
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Frequency (MHz, baseband)")
    ax.set_title(f"node{node_id}: decimated waterfall (log magnitude)")
    fig.tight_layout()
    fig.savefig(out_dir / "waterfall.png", dpi=150)
    plt.close(fig)

    # --- burst raw-duration histogram ---
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.hist(raw_span_ms, bins=30, color="#1baf7a")
    ax.set_xlabel("Raw above-threshold span (ms)")
    ax.set_ylabel("Count")
    ax.set_title(f"node{node_id}: detected-burst raw energy duration")
    fig.tight_layout()
    fig.savefig(out_dir / "burst_duration_hist.png", dpi=150)
    plt.close(fig)

    # --- SNR histogram ---
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.hist(snr_db, bins=30, color="#eda100")
    ax.set_xlabel("SNR (dB)")
    ax.set_ylabel("Count")
    ax.set_title(f"node{node_id}: per-burst SNR")
    fig.tight_layout()
    fig.savefig(out_dir / "snr_hist.png", dpi=150)
    plt.close(fig)

    # --- CFO histogram ---
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.hist(np.array(cfo_hz) / 1e3, bins=30, color="#4a3aa7")
    ax.set_xlabel("Estimated CFO (kHz)")
    ax.set_ylabel("Count")
    ax.set_title(f"node{node_id}: per-burst CFO estimate")
    fig.tight_layout()
    fig.savefig(out_dir / "cfo_hist.png", dpi=150)
    plt.close(fig)

    summary = {
        "node": node_id,
        "threshold_mad": threshold_mad,
        "min_gap_ms": min_gap_ms,
        "block_size": block_size,
        "capture_duration_s": duration_s,
        "expected_packets_from_tx_log": expected_count,
        "detected_bursts": len(bursts),
        "detection_ratio": len(bursts) / expected_count if expected_count else None,
        "median_tx_log_interval_ms": median_tx_interval_ms,
        "possible_split_pairs_(gap<0.5x_median_interval)": possible_splits,
        "raw_span_ms": {"mean": float(np.mean(raw_span_ms)), "median": float(np.median(raw_span_ms)), "p95": float(np.percentile(raw_span_ms, 95))}
        if raw_span_ms
        else None,
        "snr_db": {"mean": float(np.mean(snr_db)), "median": float(np.median(snr_db)), "min": float(np.min(snr_db))}
        if snr_db
        else None,
        "cfo_khz": {"mean": float(np.mean(cfo_hz) / 1e3), "std": float(np.std(cfo_hz) / 1e3)} if cfo_hz else None,
        "noise_floor_power": noise_floor_power,
    }
    (out_dir / "diagnostics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"[node{node_id}] detected={len(bursts)} expected={expected_count} possible_splits={possible_splits}")
    print(f"[node{node_id}] wrote {out_dir}")

    del iq, block_e, overview_e, wf
    gc.collect()

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnose EH-CLAP RF capture / burst-detection quality")
    parser.add_argument("--node", type=int, choices=(1, 2, 3), help="Analyze a single node")
    parser.add_argument("--all", action="store_true", help="Analyze all three nodes")
    parser.add_argument("--sample-rate", type=float, default=2_000_000.0)
    parser.add_argument("--threshold-mad", type=float, default=None, help="Override per-node default")
    parser.add_argument("--min-gap-ms", type=float, default=None, help="Override per-node default")
    parser.add_argument(
        "--output-dir", type=Path, default=Path(__file__).parent / "diagnostics", help="Base output directory"
    )
    args = parser.parse_args()

    if not args.node and not args.all:
        parser.error("pass --node {1,2,3} or --all")

    base = Path(__file__).parent
    nodes = (1, 2, 3) if args.all else (args.node,)

    results = {}
    for n in nodes:
        results[n] = analyze_node(
            node_id=n,
            iq_path=base / f"node{n}.iq",
            tx_log_path=base / f"node{n}_tx.csv",
            out_dir=args.output_dir / f"node{n}",
            sample_rate=args.sample_rate,
            threshold_mad=args.threshold_mad,
            min_gap_ms=args.min_gap_ms,
        )

    print("\n=== summary ===")
    for n, s in results.items():
        print(
            f"node{n}: detected={s['detected_bursts']:>4} expected={s['expected_packets_from_tx_log']:>4} "
            f"ratio={s['detection_ratio']:.2f} splits={s['possible_split_pairs_(gap<0.5x_median_interval)']}"
        )


if __name__ == "__main__":
    main()
