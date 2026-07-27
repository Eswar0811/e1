#!/usr/bin/env python3
"""
Simple RTL-SDR IQ SNR Analyzer

Usage:
    python snr_check.py node1.iq
    python snr_check.py node2.iq
"""

import sys
import numpy as np
import matplotlib.pyplot as plt


def load_iq(filename):
    raw = np.fromfile(filename, dtype=np.uint8)

    if len(raw) % 2 != 0:
        raw = raw[:-1]

    i = raw[0::2].astype(np.float32)
    q = raw[1::2].astype(np.float32)

    iq = (i - 127.5 + 1j * (q - 127.5)) / 128.0

    return iq


def moving_average(x, n):
    return np.convolve(x, np.ones(n) / n, mode="same")


def estimate_snr(iq):

    power = np.abs(iq) ** 2

    smooth = moving_average(power, 2048)

    noise_floor = np.percentile(smooth, 10)

    peak = np.max(smooth)

    snr = 10 * np.log10(peak / noise_floor)

    return smooth, noise_floor, peak, snr


def main():

    if len(sys.argv) != 2:
        print("Usage: python snr_check.py file.iq")
        return

    filename = sys.argv[1]

    iq = load_iq(filename)

    power, noise, peak, snr = estimate_snr(iq)

    print("=" * 50)
    print("File :", filename)
    print("Samples :", len(iq))
    print(f"Noise Floor : {10*np.log10(noise):.2f} dB")
    print(f"Peak Power  : {10*np.log10(peak):.2f} dB")
    print(f"Estimated SNR : {snr:.2f} dB")
    print("=" * 50)

    plt.figure(figsize=(12,4))
    plt.plot(10*np.log10(power+1e-12))
    plt.axhline(10*np.log10(noise),color='r',linestyle='--',label='Noise Floor')
    plt.title(filename)
    plt.xlabel("Sample")
    plt.ylabel("Power (dB)")
    plt.legend()
    plt.tight_layout()
    plt.show()


if __name__ == "__main__":
    main()