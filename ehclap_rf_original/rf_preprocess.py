#!/usr/bin/env python3
import argparse
import csv
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt
from scipy import signal


def read_iq_file(path: Path) -> np.ndarray:
    """
    RTL-SDR raw capture format:
    unsigned 8-bit interleaved IQ: I0 Q0 I1 Q1 ...
    Convert to complex64 centered around 0.
    """
    raw = np.fromfile(path, dtype=np.uint8)
    if len(raw) < 2:
        raise ValueError(f"File too small or empty: {path}")

    # Make even length
    if len(raw) % 2 == 1:
        raw = raw[:-1]

    i = raw[0::2].astype(np.float32)
    q = raw[1::2].astype(np.float32)

    # Center around 0 and normalize to roughly [-1, 1]
    i = (i - 127.5) / 127.5
    q = (q - 127.5) / 127.5

    return (i + 1j * q).astype(np.complex64)


def block_energy(x: np.ndarray, block_size: int) -> np.ndarray:
    """
    Compute mean power in non-overlapping blocks.
    """
    n_blocks = len(x) // block_size
    if n_blocks == 0:
        raise ValueError("IQ file is too short for the chosen block size.")
    trimmed = x[: n_blocks * block_size]
    blocks = trimmed.reshape(n_blocks, block_size)
    return np.mean(np.abs(blocks) ** 2, axis=1)


def detect_bursts(
    iq: np.ndarray,
    sample_rate: float,
    block_size: int = 4096,
    threshold_mad: float = 8.0,
    min_gap_ms: float = 120.0,
    pad_ms: float = 30.0,
    window_ms: float = 120.0,
):
    """
    Detect bursts by block energy thresholding.

    Returns a list of dicts with:
      - start_sample
      - end_sample
      - center_sample
    """
    e = block_energy(iq, block_size)

    med = np.median(e)
    mad = np.median(np.abs(e - med)) + 1e-12
    threshold = med + threshold_mad * mad

    above = np.where(e > threshold)[0]
    if len(above) == 0:
        raise RuntimeError(
            "No bursts detected. Try lowering threshold_mad (e.g. 6.0) "
            "or check that the transmitter is active."
        )

    # Group consecutive blocks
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

    # Convert gaps from milliseconds to blocks
    min_gap_blocks = max(1, int((min_gap_ms / 1000.0) * sample_rate / block_size))
    pad_samples = int((pad_ms / 1000.0) * sample_rate)
    window_samples = int((window_ms / 1000.0) * sample_rate)

    # Merge groups if too close
    merged = []
    cur_start, cur_end = groups[0]
    for g0, g1 in groups[1:]:
        if g0 - cur_end <= min_gap_blocks:
            cur_end = g1
        else:
            merged.append((cur_start, cur_end))
            cur_start, cur_end = g0, g1
    merged.append((cur_start, cur_end))

    bursts = []
    for b0, b1 in merged:
        block_center = (b0 + b1) // 2
        center_sample = block_center * block_size + block_size // 2

        start_sample = max(0, center_sample - window_samples // 2 - pad_samples)
        end_sample = min(len(iq), center_sample + window_samples // 2 + pad_samples)

        bursts.append(
            {
                "start_sample": start_sample,
                "end_sample": end_sample,
                "center_sample": center_sample,
                "threshold": float(threshold),
            }
        )

    return bursts


def stft_image(
    segment: np.ndarray,
    sample_rate: float,
    nperseg: int = 1024,
    noverlap: int = 768,
    crop_size=(128, 128),
    use_adjacent_ratio: bool = True,
):
    """
    Create a normalized spectrogram image from a complex IQ segment.

    Pipeline:
      1) STFT
      2) fftshift
      3) log magnitude
      4) adjacent-column ratio (optional)
      5) central crop
      6) min-max normalization to [0, 255]
    """
    f, t, z = signal.stft(
        segment,
        fs=sample_rate,
        window="hann",
        nperseg=nperseg,
        noverlap=noverlap,
        nfft=nperseg,
        return_onesided=False,
        boundary=None,
        padded=False,
    )

    spec = np.abs(np.fft.fftshift(z, axes=0)) + 1e-12

    # Log magnitude
    spec = np.log1p(spec)

    # Adjacent-column ratio
    if use_adjacent_ratio and spec.shape[1] > 1:
        ratio = spec[:, 1:] / (spec[:, :-1] + 1e-12)
        spec = np.log1p(ratio)

    # Central crop/pad
    target_h, target_w = crop_size
    h, w = spec.shape

    # Pad if too small
    pad_h = max(0, target_h - h)
    pad_w = max(0, target_w - w)
    if pad_h > 0 or pad_w > 0:
        spec = np.pad(
            spec,
            ((pad_h // 2, pad_h - pad_h // 2), (pad_w // 2, pad_w - pad_w // 2)),
            mode="constant",
            constant_values=0.0,
        )
        h, w = spec.shape

    # Crop center
    top = (h - target_h) // 2
    left = (w - target_w) // 2
    spec = spec[top : top + target_h, left : left + target_w]

    # Normalize to 0..255
    mn = float(np.min(spec))
    mx = float(np.max(spec))
    if mx - mn < 1e-12:
        img = np.zeros_like(spec, dtype=np.uint8)
    else:
        img = ((spec - mn) / (mx - mn) * 255.0).astype(np.uint8)

    return img


def save_spectrogram_png(img: np.ndarray, out_path: Path):
    plt.figure(figsize=(4, 4), dpi=150)
    plt.imshow(img, aspect="auto", origin="lower", cmap="gray")
    plt.axis("off")
    plt.tight_layout(pad=0)
    plt.savefig(out_path, bbox_inches="tight", pad_inches=0)
    plt.close()


def main():
    parser = argparse.ArgumentParser(description="EH-CLAP RF preprocessing for RTL-SDR IQ captures")
    parser.add_argument("--input", required=True, help="Path to .iq file")
    parser.add_argument("--output", required=True, help="Output directory")
    parser.add_argument("--sample-rate", type=float, default=2_000_000.0, help="RTL-SDR sample rate")
    parser.add_argument("--block-size", type=int, default=4096, help="Energy detection block size")
    parser.add_argument("--threshold-mad", type=float, default=8.0, help="Burst detection threshold")
    parser.add_argument("--window-ms", type=float, default=120.0, help="Window length around each burst")
    parser.add_argument(
        "--min-gap-ms",
        type=float,
        default=120.0,
        help="Merge candidate bursts separated by less than this gap (detect_bursts()'s own default; "
        "raise this if a single real transmission is fragmenting into multiple detections -- see "
        "diagnose_captures.py)",
    )
    parser.add_argument("--pad-ms", type=float, default=30.0, help="Padding added around each detected burst window")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    output_dir = Path(args.output).expanduser().resolve()
    segments_dir = output_dir / "segments"
    spec_dir = output_dir / "spectrograms"
    output_dir.mkdir(parents=True, exist_ok=True)
    segments_dir.mkdir(parents=True, exist_ok=True)
    spec_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading: {input_path}")
    iq = read_iq_file(input_path)
    print(f"Loaded {len(iq)} IQ samples")

    bursts = detect_bursts(
        iq,
        sample_rate=args.sample_rate,
        block_size=args.block_size,
        threshold_mad=args.threshold_mad,
        min_gap_ms=args.min_gap_ms,
        pad_ms=args.pad_ms,
        window_ms=args.window_ms,
    )

    print(f"Detected {len(bursts)} bursts")

    metadata_path = output_dir / "metadata.csv"
    with open(metadata_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "packet_id",
            "start_sample",
            "end_sample",
            "center_sample",
            "num_samples",
            "segment_file",
            "spectrogram_file",
        ])

        for idx, b in enumerate(bursts, start=1):
            seg = iq[b["start_sample"]: b["end_sample"]]

            seg_file = segments_dir / f"packet_{idx:04d}.npy"
            spec_file = spec_dir / f"packet_{idx:04d}.png"

            np.save(seg_file, seg)

            img = stft_image(
                seg,
                sample_rate=args.sample_rate,
                nperseg=1024,
                noverlap=768,
                crop_size=(128, 128),
                use_adjacent_ratio=True,
            )
            save_spectrogram_png(img, spec_file)

            writer.writerow([
                idx,
                b["start_sample"],
                b["end_sample"],
                b["center_sample"],
                len(seg),
                str(seg_file.relative_to(output_dir)),
                str(spec_file.relative_to(output_dir)),
            ])

            print(f"Saved packet {idx:04d}: {len(seg)} samples")

    print("\nDone.")
    print(f"Metadata: {metadata_path}")
    print(f"Segments: {segments_dir}")
    print(f"Spectrograms: {spec_dir}")


if __name__ == "__main__":
    main()