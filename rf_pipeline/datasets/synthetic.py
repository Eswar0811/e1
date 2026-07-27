"""Synthetic multi-device IQ generator (Phase F1/F11 stand-in for public/RTL-SDR data).

Mirrors ``puf_simulation.synthetic.generator.SRAMGenerator``: each simulated
device is defined by a seed, from which a fixed :class:`DeviceFingerprint` —
IQ amplitude/phase imbalance, DC offset, carrier frequency offset, phase
noise, PA nonlinearity — is fabricated once. Every burst that device
transmits is modulated fresh (independent random bits/noise/SNR draw) and
then passed through that *same* fixed fingerprint, which is exactly the
CNN-learnable signal RF fingerprinting exploits: device-to-device hardware
variation, stable across transmissions.

This is the "works immediately" dataset. Nothing downstream (preprocessing,
synchronization, transforms, features, models, training) knows or cares that
the recordings came from here instead of a real RTL-SDR capture or a public
dataset — they all consume :class:`rf_pipeline.io.base.IQRecording` objects
via :class:`rf_pipeline.io.synthetic_source.SyntheticIQSource`.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal.windows import gaussian

from rf_pipeline.config.schema import SyntheticDatasetConfig
from rf_pipeline.io.base import IQRecording


@dataclass(slots=True, frozen=True)
class DeviceFingerprint:
    """Fixed per-device hardware impairments — the thing an RF fingerprint CNN learns to recognize."""

    device_id: int
    label: str
    iq_amplitude_imbalance_db: float
    iq_phase_imbalance_deg: float
    dc_offset_i: float
    dc_offset_q: float
    cfo_ppm: float
    phase_noise_std_rad: float
    pa_nonlinearity_gain: float


def _device_rng(seed: int, device_id: int) -> np.random.Generator:
    """Independent, reproducible RNG stream per device (see SRAMGenerator._boot_rng for why spawn_key)."""
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(device_id,)))


def _burst_rng(seed: int, device_id: int, burst_index: int) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(device_id, burst_index)))


def _gfsk_baseband(bits: np.ndarray, samples_per_symbol: int, modulation_index: float = 0.5) -> np.ndarray:
    """Gaussian-filtered continuous-phase FSK baseband from bipolar symbols."""
    symbols = 2.0 * bits.astype(np.float64) - 1.0
    upsampled = np.repeat(symbols, samples_per_symbol)

    bt = 0.5
    span_symbols = 3
    taps = span_symbols * samples_per_symbol
    std = samples_per_symbol / (2.0 * np.pi * bt)
    kernel = gaussian(taps, std=std)
    kernel /= kernel.sum()
    freq = np.convolve(upsampled, kernel, mode="same")

    phase = 2.0 * np.pi * modulation_index * np.cumsum(freq) / samples_per_symbol
    return np.exp(1j * phase).astype(np.complex64)


def _apply_device_impairments(
    x: np.ndarray, device: DeviceFingerprint, sample_rate_hz: float, center_freq_hz: float
) -> np.ndarray:
    # Memoryless PA nonlinearity (third-order AM/AM compression).
    y = x + device.pa_nonlinearity_gain * x * np.abs(x) ** 2

    # IQ amplitude/phase imbalance between the I and Q branches.
    gain = 10.0 ** (device.iq_amplitude_imbalance_db / 20.0)
    phi = np.radians(device.iq_phase_imbalance_deg)
    i, q = y.real, y.imag
    q_imbalanced = gain * (q * np.cos(phi) + i * np.sin(phi))
    y = i + 1j * q_imbalanced

    # DC offset.
    y = y + complex(device.dc_offset_i, device.dc_offset_q)

    # Carrier frequency offset from the device's local oscillator error.
    cfo_hz = device.cfo_ppm * 1e-6 * center_freq_hz
    t = np.arange(y.shape[0]) / sample_rate_hz
    y = y * np.exp(1j * 2.0 * np.pi * cfo_hz * t)

    return y.astype(np.complex64)


class SyntheticDeviceGenerator:
    """Fabricates ``config.num_devices`` device fingerprints and generates labeled bursts from them."""

    def __init__(self, config: SyntheticDatasetConfig, seed: int) -> None:
        self.config = config
        self.seed = seed
        self.devices = self._fabricate_devices()

    def _fabricate_devices(self) -> list[DeviceFingerprint]:
        ranges = self.config.impairments
        devices = []
        for device_id in range(self.config.num_devices):
            rng = _device_rng(self.seed, device_id)
            devices.append(
                DeviceFingerprint(
                    device_id=device_id,
                    label=f"device_{device_id:03d}",
                    iq_amplitude_imbalance_db=rng.uniform(*ranges.iq_amplitude_imbalance_db),
                    iq_phase_imbalance_deg=rng.uniform(*ranges.iq_phase_imbalance_deg),
                    dc_offset_i=rng.uniform(*ranges.dc_offset_i),
                    dc_offset_q=rng.uniform(*ranges.dc_offset_q),
                    cfo_ppm=rng.uniform(*ranges.cfo_ppm),
                    phase_noise_std_rad=rng.uniform(*ranges.phase_noise_std_rad),
                    pa_nonlinearity_gain=rng.uniform(*ranges.pa_nonlinearity_gain),
                )
            )
        return devices

    @property
    def samples_per_symbol(self) -> int:
        return max(1, round(self.config.sample_rate_hz / self.config.symbol_rate_hz))

    def generate_burst(self, device: DeviceFingerprint, burst_index: int) -> IQRecording:
        """One labeled, noise-embedded, guard-padded recording for ``device``.

        Reproducible: identical for the same ``(seed, device.device_id, burst_index)``.
        """
        cfg = self.config
        rng = _burst_rng(self.seed, device.device_id, burst_index)
        sps = self.samples_per_symbol

        bits = rng.integers(0, 2, size=cfg.burst_symbols)
        baseband = _gfsk_baseband(bits, sps)
        impaired = _apply_device_impairments(baseband, device, cfg.sample_rate_hz, cfg.center_freq_hz)

        # Phase noise: a random-walk phase applied after amplitude-domain impairments.
        phase_walk = np.cumsum(rng.normal(0.0, device.phase_noise_std_rad, size=impaired.shape[0]))
        impaired = (impaired * np.exp(1j * phase_walk)).astype(np.complex64)

        snr_db = float(rng.uniform(*cfg.snr_db_range))
        signal_power = float(np.mean(np.abs(impaired) ** 2))
        noise_power = signal_power / (10.0 ** (snr_db / 10.0)) if signal_power > 0 else 1e-6

        def _awgn(n: int) -> np.ndarray:
            return np.sqrt(noise_power / 2.0) * (rng.standard_normal(n) + 1j * rng.standard_normal(n))

        burst_noisy = impaired + _awgn(impaired.shape[0])
        guard_len = cfg.burst_spacing_symbols * sps
        pre_guard = _awgn(guard_len)
        post_guard = _awgn(guard_len)

        samples = np.concatenate([pre_guard, burst_noisy, post_guard]).astype(np.complex64)

        return IQRecording(
            samples=samples,
            sample_rate_hz=cfg.sample_rate_hz,
            center_freq_hz=cfg.center_freq_hz,
            label=device.label,
            metadata={
                "device_id": device.device_id,
                "burst_index": burst_index,
                "snr_db": snr_db,
                "burst_start_sample": guard_len,
                "burst_length_samples": burst_noisy.shape[0],
                "source": "synthetic",
            },
        )

    def iter_dataset(self) -> list[IQRecording]:
        """Every ``(device, burst)`` recording, in deterministic device-major order."""
        return [
            self.generate_burst(device, burst_index)
            for device in self.devices
            for burst_index in range(self.config.bursts_per_device)
        ]
