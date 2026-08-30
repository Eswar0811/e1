"""E4c -- synthetic/real ratio training ablation on the LoRa_RFFI dataset.

Question: how does the synthetic fraction of the TRAINING pool affect
generalization to the real, held-out Liverpool test set?

Every reported accuracy/AUROC comes from the real ``dataset_seen_devices.h5``
test split. Synthetic data is training-only and never enters evaluation.

Conventions are inherited from ``e4_paper_pipeline.py``: identical PHY
constants, identical ``data``/``label``/``CFO``/``RSS`` H5 layout, identical
I-then-Q concatenation, identical channel-independent spectrogram front end,
identical ``_LightCNN`` architecture.

Deviations from the task guide, each forced by a measured property of the
real data and each documented at its call site:

  1. The guide's generator writes a per-device CFO straight onto the IQ. The
     real dataset's IQ is CFO-COMPENSATED before it is saved (source paper
     Sec. II-C; independently reconfirmed here and by this repo's own
     ``step2b_cfo_investigation``, r=-0.02). Measured on the guide's
     generator verbatim, synthetic IQ carries CFO at r=+0.999 with a 2380 Hz
     per-device span, against 65 Hz recoverable from real IQ -- a 36x
     mismatch on the generator's single strongest fingerprint. The generator
     therefore models the RECEIVER chain too: synthetic packets go through
     the same dechirp CFO compensation the real capture applied, so both
     domains sit in the same post-compensation space. ``compensate_cfo``
     exposes this; the uncompensated path is retained for the ablation over
     the fix itself.

  2. The guide's realism-gate Part B tests ``acc > 0.033`` against a chance
     level of 1/30 = 0.03333. The threshold is BELOW chance, so a generator
     emitting pure noise passes. Replaced with a one-sided binomial test
     against chance at alpha=0.01.

  3. Gradient clipping at max-norm 1.0, applied IDENTICALLY to every mix and
     seed (permitted by the guide's Step 5). Without it the base pipeline
     diverges from initialization on some seeds -- prior E4b run, real_only
     seed 1: best val loss 4.763 > ln(30)=3.401, i.e. worse than uniform,
     early-stopped at epoch 11, test accuracy 0.0343 = chance. Aggregating
     that with healthy seeds produced 0.257 +/- 0.193, error bars far wider
     than any plausible ratio effect.

  4. ``n_classes`` is fixed at 30 rather than derived via
     ``max(y_train.max(), y_test.max())`` as the base pipeline does -- the
     latter reads the test labels, a (mild) contamination this module's
     Step 3 guard would otherwise trip on.
"""

from __future__ import annotations

import os

# Must be set BEFORE torch/scipy/sklearn load their OpenMP runtimes. This
# machine has two libomp copies (one via torch, one via the scipy/sklearn
# stack); letting both spin up thread pools segfaults the training loop
# (SIGSEGV, reproducible). Pinning OpenMP to one thread is not a slowdown
# here because the actual training runs on MPS -- measured 3.6 s/epoch at
# N_TRAIN=15000 vs the 24 s/epoch the CPU-only E4b configuration managed.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import argparse
import json
import time
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from scipy.stats import binomtest
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import precision_recall_fscore_support, roc_curve
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler, label_binarize

from e4_public_rffi.e4_paper_pipeline import (
    _channel_independent_spectrogram,
    _LightCNN,
)

# --- PHY constants: must match the real pipeline exactly -------------------
CENTER_FREQ_HZ = 868.1e6
SAMPLE_RATE_HZ = 1_000_000.0
SYMBOL_LEN = 1024
LORA_BW_HZ = 125_000.0
N_PREAMBLE = 8
IQ_LEN = 8192
N_DEVICES = 30

assert SYMBOL_LEN * N_PREAMBLE == IQ_LEN

_HERE = Path(__file__).resolve().parent
_OUT_DIR = _HERE / "E4c_ratio_results"
_PLOTS_DIR = _OUT_DIR / "plots"
_CACHE_DIR = Path(
    "/private/tmp/claude-501/-Users-srivishvaeswarvelliangiri-Desktop-e1/"
    "2df3ae72-591f-47df-afd6-7d8be14cc004/scratchpad/e4c_cache"
)

# The train split is NOT at e4_paper_pipeline's _RAW_DATA_DIR any more (that
# Train/ directory holds only a .DS_Store). This is the surviving copy of the
# same extraction -- verified identical: 30000x16384 float64, mtime 2021-03-12,
# and its CFO min/max reproduce E4b_summary.json's measured values exactly.
_TRAIN_H5 = Path(
    "/Users/srivishvaeswarvelliangiri/Downloads/eh-clap-v2-picnn/datasets/raw/"
    "lora_rffi_real/dataset_training_aug.h5"
)
_TEST_H5 = Path(
    "/Users/srivishvaeswarvelliangiri/Downloads/Research/data/raw/lora_rffi_e4/"
    "extracted/dataset/Test/dataset_seen_devices.h5"
)

# --- experiment configuration ---------------------------------------------
N_TRAIN = 15000  # constant across ALL mixes; only the ratio varies
SYNTH_FRACTIONS = [0.0, 0.3, 0.5, 0.7, 1.0]
SEEDS = [0, 1, 2]
GEN_SEED_BASE = 12345
SNR_DB_RANGE = (5.0, 25.0)
CHANCE = 1.0 / N_DEVICES

_N_EPOCHS = 250  # was 100; 9/15 and 7/15 runs were still improving at that cap
# DEVIATION from the guide's Step 5, which fixes patience=10. Applied
# IDENTICALLY to every mix and seed, and authorized explicitly by the user
# after the evidence below; never tuned per-mix.
#
# patience=10 -- not divergence, and not the generator -- was the sole source
# of this sweep's +/-0.13 error bars. Measured on 60-epoch curves with early
# stopping DISABLED (N=15000, 100% real, clip=5.0):
#
#   seed | patience=10 fires | true best epoch | val loss taken -> true | val acc
#      0 |        15         |       46        |   2.827 -> 1.529       |  0.458
#      1 |        33         |       23        |   1.799 -> 1.799       |  0.379
#      2 |        12         |       23        |   3.200 -> 1.725       |  0.401
#
# Allowed to train, every seed converges to val loss 1.5-1.8 and val accuracy
# 0.38-0.46 (mean 0.41 +/- 0.04). The 0.077-0.372 spread was early stopping
# firing at a random point on a spiky validation curve and freezing whatever
# checkpoint was best so far. The guide's Step 5 correctly anticipates
# "val-loss spikes", but its offered remedies (clipping, lower LR) treat the
# spikes; the damage is early stopping REACTING to them. 25 covers the widest
# observed gap between a local and the true best (~26 epochs).
_EARLY_STOP_PATIENCE = 40
_VAL_FRACTION = 0.15
_BATCH_SIZE = 64
_LR = 1e-3
# fix (3); identical for every mix and seed. Chosen ONCE by a sweep over
# {none, 8, 5, 2, 1} scored on mean best-val-loss with zero divergent seeds
# -- both criteria computed from the TRAINING pool; test data is never
# consulted for this choice. Measured grad-norm medians on this task are
# 1.58 (seed 0) and 3.36 (seed 1), so the obvious-looking 1.0 sits BELOW the
# median and clips 70-90% of batches -- it stops divergence only by acting
# as a blanket LR cut, and models then early-stop barely above uniform
# (best val loss 3.39/3.38/2.82 vs ln(30)=3.401). 5.0 catches the outlier
# batches that actually cause divergence while leaving normal steps intact:
# 0/3 diverged, mean val loss 2.609 vs 2.749 at 1.0 and 3.111 unclipped.
_GRAD_CLIP_NORM = 5.0

_DEVICE = torch.device("mps" if torch.backends.mps.is_available() else "cpu")


# ---------------------------------------------------------------------------
# Step 0 -- measure the real dataset's impairment ranges
# ---------------------------------------------------------------------------


def measure_real_ranges(train_h5_path: Path) -> dict:
    with h5py.File(train_h5_path, "r") as f:
        cfo = f["CFO"][:].flatten().astype(float)
        rss = f["RSS"][:].flatten().astype(float)
    ranges = {
        "cfo_min": float(np.min(cfo)), "cfo_max": float(np.max(cfo)),
        "cfo_mean": float(np.mean(cfo)), "cfo_std": float(np.std(cfo)),
        "rss_min": float(np.min(rss)), "rss_max": float(np.max(rss)),
    }
    print("Real CFO range (Hz):", ranges["cfo_min"], "to", ranges["cfo_max"])
    print("Real RSS range:", ranges["rss_min"], "to", ranges["rss_max"])
    return ranges


# ---------------------------------------------------------------------------
# Receiver-side CFO compensation -- mirrors the real capture's preprocessing
# ---------------------------------------------------------------------------


def _ideal_upchirp(n: int = SYMBOL_LEN) -> np.ndarray:
    t = np.arange(n) / SAMPLE_RATE_HZ
    T = n / SAMPLE_RATE_HZ
    return np.exp(1j * 2.0 * np.pi * (-LORA_BW_HZ / 2.0 + LORA_BW_HZ / (2.0 * T) * t) * t)


def estimate_cfo_dechirp(iq: np.ndarray, nfft: int = 16384) -> np.ndarray:
    """Matched-filter dechirp CFO estimate, averaged over the preamble's
    symbols. Same estimator e4_paper_pipeline.py uses for its recoverability
    probe, so 'compensated' means the same thing in both domains.

    Left at native FFT bin resolution (fs/nfft = 61 Hz) deliberately: no
    sub-bin interpolation. The resulting residual reproduces the real data's
    own post-compensation residual scale (measured: 65 Hz per-device span)
    rather than driving it to an unrealistic zero."""
    ref_conj = np.conj(_ideal_upchirp())
    freqs = np.fft.fftshift(np.fft.fftfreq(nfft, d=1.0 / SAMPLE_RATE_HZ))
    iq = np.atleast_2d(iq)
    est = np.zeros(len(iq))
    for i, packet in enumerate(iq):
        acc = None
        for s in range(N_PREAMBLE):
            seg = packet[s * SYMBOL_LEN : (s + 1) * SYMBOL_LEN] * ref_conj
            spec = np.abs(np.fft.fftshift(np.fft.fft(seg, nfft)))
            acc = spec if acc is None else acc + spec
        est[i] = freqs[int(np.argmax(acc))]
    return est


def compensate_cfo(iq: np.ndarray) -> np.ndarray:
    """Remove each packet's estimated carrier offset, as the real receiver
    chain did before the preamble was saved."""
    iq = np.atleast_2d(iq)
    est = estimate_cfo_dechirp(iq)
    t = np.arange(iq.shape[1]) / SAMPLE_RATE_HZ
    return iq * np.exp(-1j * 2 * np.pi * est[:, None] * t[None, :])


def measure_post_compensation_residual(train_h5_path: Path, per_device: int = 20,
                                       seed: int = 0) -> dict:
    """The real capture already applied CFO compensation, but not perfectly.
    What is left is the only carrier-offset fingerprint a model trained on
    this dataset could possibly use, so the synthetic generator has to match
    its scale rather than the (removed) raw CFO's.

    Decomposes the residual into a per-device systematic term and per-packet
    estimation noise via a one-way ANOVA across devices:
    F = 1 + n * var_dev / var_within."""
    from scipy.stats import f_oneway
    rng = np.random.default_rng(seed)
    with h5py.File(train_h5_path, "r") as f:
        label = f["label"][:].flatten().astype(int)
        idx = []
        for d in np.unique(label):
            di = np.where(label == d)[0]
            idx.extend(rng.choice(di, size=per_device, replace=False).tolist())
        idx = np.array(sorted(idx))
        data = f["data"][idx, :]
    half = data.shape[1] // 2
    iq = (data[:, :half] + 1j * data[:, half:]).astype(np.complex64)
    est = estimate_cfo_dechirp(iq)
    lab = label[idx]
    F_stat, p_val = f_oneway(*[est[lab == d] for d in np.unique(lab)])
    ratio = max((float(F_stat) - 1.0) / per_device, 0.0)
    var_within = float(np.var(est)) / (1.0 + ratio)
    out = {
        "residual_total_std_hz": float(np.std(est)),
        "residual_per_packet_std_hz": float(np.sqrt(var_within)),
        "residual_per_device_std_hz": float(np.sqrt(var_within * ratio)),
        "anova_F": float(F_stat), "anova_p": float(p_val),
        "n_probe_packets": int(len(idx)),
    }
    print(f"Real post-compensation CFO residual: total {out['residual_total_std_hz']:.1f} Hz "
          f"= per-device {out['residual_per_device_std_hz']:.2f} Hz (systematic, ANOVA "
          f"F={F_stat:.2f} p={p_val:.3g}) + per-packet {out['residual_per_packet_std_hz']:.1f} Hz "
          "(estimation noise). The per-device term is the entire surviving CFO fingerprint.")
    return out


# ---------------------------------------------------------------------------
# Step 1 -- synthetic LoRa generator
# ---------------------------------------------------------------------------


class SyntheticLoRaGenerator:
    """SF7/125 kHz LoRa preamble IQ with per-device hardware impairments
    drawn from the REAL dataset's measured ranges. Per-device parameters are
    sampled ONCE and fixed -- that is what makes a device fingerprintable.

    Design rule: synthetic data must be AT LEAST as hard as real data.
    Never tune these ranges to raise model accuracy.
    """

    def __init__(self, real_ranges, n_devices=N_DEVICES, seed=0,
                 snr_db_range=SNR_DB_RANGE, compensate_cfo_out=True,
                 residual=None):
        self.rng = np.random.default_rng(seed)
        # Measured post-compensation residual the synthetic packets must
        # reproduce once their own CFO is compensated out. None => the
        # guide's verbatim behaviour (no compensation, no residual model).
        self.residual = residual
        self.n_devices = n_devices
        self.snr_db_range = snr_db_range
        # See module docstring, deviation (1). With this False the generator
        # is the guide's verbatim behaviour.
        self.compensate_cfo_out = compensate_cfo_out
        self.device_params = []
        for _ in range(n_devices):
            self.device_params.append({
                # CFO: per-device constant within the REAL measured range
                "cfo_hz": self.rng.uniform(real_ranges["cfo_min"],
                                           real_ranges["cfo_max"]),
                # I/Q amplitude imbalance: 0.5-2 dB -> linear gain on Q
                "iq_gain": 10 ** (self.rng.uniform(0.5, 2.0) / 20.0),
                # I/Q phase imbalance: 1-5 degrees
                "iq_phase": np.deg2rad(self.rng.uniform(1.0, 5.0)),
                # Phase-noise random-walk step std (rad/sample)
                "pn_step": self.rng.uniform(1e-3, 5e-3),
                # PA third-order nonlinearity coefficient (mild)
                "pa_a3": self.rng.uniform(-0.05, -0.005),
                # Post-compensation residual carrier offset: per-device
                # systematic term at the REAL measured scale (~7.5 Hz),
                # i.e. the only CFO fingerprint that survives the receiver
                # chain. Three orders of magnitude below the raw CFO the
                # guide writes onto the IQ.
                "resid_cfo_hz": (self.rng.normal(0.0, residual["residual_per_device_std_hz"])
                                 if residual else 0.0),
            })

    def _base_chirp(self):
        t = np.arange(SYMBOL_LEN) / SAMPLE_RATE_HZ
        k = LORA_BW_HZ / (SYMBOL_LEN / SAMPLE_RATE_HZ)
        phase = 2 * np.pi * (-LORA_BW_HZ / 2 * t + 0.5 * k * t**2)
        return np.exp(1j * phase).astype(np.complex64)

    def _preamble_block(self, count):
        """`count` preambles at once -- (count, 8192). Vectorized for speed;
        numerically identical to tiling one chirp per packet."""
        return np.tile(self._base_chirp(), (count, N_PREAMBLE))

    def _apply_impairments_block(self, sig, p):
        n = sig.shape[1]
        t = (np.arange(n) / SAMPLE_RATE_HZ)[None, :]
        # 1) CFO: per-device constant carrier offset
        sig = sig * np.exp(1j * 2 * np.pi * p["cfo_hz"] * t)
        # 2) Phase noise: per-packet cumulative random walk
        pn = np.cumsum(self.rng.normal(0, p["pn_step"], sig.shape), axis=1)
        sig = sig * np.exp(1j * pn)
        # 3) I/Q imbalance: gain + phase error on the quadrature component
        i = np.real(sig)
        q = np.imag(sig) * p["iq_gain"]
        q = q * np.cos(p["iq_phase"]) + i * np.sin(p["iq_phase"])
        sig = i + 1j * q
        # 4) PA nonlinearity: mild AM/AM third-order. Measured contribution
        #    after the RMS normalization below is ~0.3% -- the preamble is
        #    near-constant-envelope, so this is close to a constant scale
        #    that normalization removes. Kept for fidelity to the spec, not
        #    relied on as a fingerprint.
        amp = np.abs(sig)
        sig = sig * (1 + p["pa_a3"] * amp**2)
        return sig

    def _add_awgn_block(self, sig):
        snr_db = self.rng.uniform(*self.snr_db_range, size=(sig.shape[0], 1))
        sig_pow = np.mean(np.abs(sig) ** 2, axis=1, keepdims=True)
        noise_pow = sig_pow / (10 ** (snr_db / 10))
        noise = (self.rng.normal(0, 1, sig.shape) + 1j * self.rng.normal(0, 1, sig.shape))
        noise *= np.sqrt(noise_pow / 2)
        return sig + noise

    def generate(self, packets_per_device):
        """Returns iq (N,8192 complex64), labels (N,), cfo (N,)."""
        iq_list, label_list, cfo_list = [], [], []
        for d in range(self.n_devices):
            p = self.device_params[d]
            sig = self._preamble_block(packets_per_device).astype(np.complex128)
            sig = self._apply_impairments_block(sig, p)
            sig = self._add_awgn_block(sig)
            if self.compensate_cfo_out:
                sig = compensate_cfo(sig)
                if self.residual is not None:
                    # per-device systematic + per-packet estimation noise,
                    # both at the measured real scale
                    t = (np.arange(sig.shape[1]) / SAMPLE_RATE_HZ)[None, :]
                    jitter = self.rng.normal(
                        0.0, self.residual["residual_per_packet_std_hz"],
                        size=(sig.shape[0], 1))
                    off = p["resid_cfo_hz"] + jitter
                    sig = sig * np.exp(1j * 2 * np.pi * off * t)
            # RMS-normalize to match real-data preprocessing convention
            sig = sig / (np.sqrt(np.mean(np.abs(sig) ** 2, axis=1, keepdims=True)) + 1e-12)
            iq_list.append(sig.astype(np.complex64))
            label_list.append(np.full(packets_per_device, d + 1, dtype=int))
            cfo_list.append(np.full(packets_per_device, p["cfo_hz"], dtype=float))
        return (np.concatenate(iq_list), np.concatenate(label_list),
                np.concatenate(cfo_list))

    def to_h5_layout(self, iq):
        """(N,8192 complex) -> (N,16384 float) I-then-Q, matching on-disk."""
        return np.concatenate([np.real(iq), np.imag(iq)], axis=1).astype(np.float64)


def h5_layout_to_iq(data: np.ndarray) -> np.ndarray:
    """Inverse of ``SyntheticLoRaGenerator.to_h5_layout`` -- and byte-for-byte
    the same unpacking ``load_real_h5`` applies to the real file.

    Routing synthetic packets through the on-disk layout and back is not
    ceremony: it is what makes 'drop-in compatible with the real pipeline' a
    tested claim rather than an assertion. It also guards a live bug -- the
    task guide's Step 2 feeds ``to_h5_layout(iq)`` (N,16384 REAL) straight
    into the spectrogram front end, which expects (N,8192) COMPLEX. numpy
    casts it silently and yields 126 time frames instead of 62, so the
    synthetic tensor will not concatenate with the real one."""
    half = data.shape[1] // 2
    return (data[:, :half] + 1j * data[:, half:]).astype(np.complex64)


# ---------------------------------------------------------------------------
# Real data loading + Step 3 contamination guard
# ---------------------------------------------------------------------------


def load_real_h5(path: Path) -> dict:
    with h5py.File(path, "r") as f:
        data = f["data"][:]
        label = f["label"][:].flatten().astype(int)
        cfo = f["CFO"][:].flatten().astype(float)
        rss = f["RSS"][:].flatten().astype(float)
    half = data.shape[1] // 2
    iq = (data[:, :half] + 1j * data[:, half:]).astype(np.complex64)
    return {"iq": iq, "label": label, "cfo": cfo, "rss": rss}


class LockedTestSet:
    """Step 3 -- the real test set, readable only from the final eval.

    Any attribute read outside an ``unlock()`` block raises. This is a
    runtime guard, not a convention: it is what lets the report state that
    test data was touched once per (mix, seed), at eval only."""

    def __init__(self, payload: dict):
        object.__setattr__(self, "_payload", payload)
        object.__setattr__(self, "_unlocked", False)
        object.__setattr__(self, "_access_log", [])

    def unlock(self, reason: str):
        return _TestUnlock(self, reason)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if not object.__getattribute__(self, "_unlocked"):
            raise RuntimeError(
                f"CONTAMINATION GUARD: real test set accessed ('{name}') outside "
                "an unlock() block. Test data is for the final eval only."
            )
        return object.__getattribute__(self, "_payload")[name]

    @property
    def access_log(self):
        return list(object.__getattribute__(self, "_access_log"))

    def n_packets_unguarded(self):
        """Shape only -- no sample or label content. Used for the Step 3
        assertion, which must run before any training."""
        return len(object.__getattribute__(self, "_payload")["label"])


class _TestUnlock:
    def __init__(self, locked, reason):
        self.locked, self.reason = locked, reason

    def __enter__(self):
        object.__setattr__(self.locked, "_unlocked", True)
        object.__getattribute__(self.locked, "_access_log").append(self.reason)
        return self.locked

    def __exit__(self, *exc):
        object.__setattr__(self.locked, "_unlocked", False)
        return False


# ---------------------------------------------------------------------------
# Spectrogram cache -- computed once, reused by every mix and seed
# ---------------------------------------------------------------------------


def _cached_spectrogram(name: str, iq_fn) -> np.ndarray:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _CACHE_DIR / f"{name}.npy"
    if path.exists():
        print(f"  [cache hit ] {name}")
        return np.load(path, mmap_mode="r")
    t0 = time.time()
    spec = _channel_independent_spectrogram(iq_fn())
    np.save(path, spec)
    print(f"  [cache miss] {name}: {spec.shape} in {time.time()-t0:.1f}s")
    return np.load(path, mmap_mode="r")


def stratified_indices(labels: np.ndarray, n_total: int, seed: int) -> np.ndarray:
    """Stratified subsample: n_total//30 packets per device, remainder spread
    deterministically over the lowest device ids."""
    rng = np.random.default_rng(seed)
    devs = np.unique(labels)
    per, extra = divmod(n_total, len(devs))
    out = []
    for k, d in enumerate(devs):
        take = per + (1 if k < extra else 0)
        idx = np.where(labels == d)[0]
        if take > len(idx):
            raise ValueError(f"device {d}: asked {take}, pool has {len(idx)}")
        out.append(rng.choice(idx, size=take, replace=False))
    return np.sort(np.concatenate(out))


def stratified_train_val_split(y: np.ndarray, val_fraction: float, seed: int):
    """Deterministic per-seed, per-device train/val split.

    Replaces ``train_test_split(..., random_state=seed, stratify=y)``, whose
    output depends on the ROW ORDER of the array handed to it. build_mix used
    to shuffle the pool first, so the validation set moved with the mix and
    became a hidden source of variance -- one f=0.0 seed drew a split that
    froze it at chance (0.0333, stopped at epoch 26) and produced the +/-0.238
    that made f=0.0 vs f=0.3 undecidable.

    Sampling within each device's own index block makes the split a function
    of (labels, seed) alone, and guarantees every one of the 30 devices is
    represented in validation -- a device missing from val inflates val loss
    artificially and can trip early stopping for reasons unrelated to fit."""
    rng = np.random.default_rng(10_000 + seed)
    val_parts = []
    for d in np.unique(y):
        idx = np.where(y == d)[0]
        n_val = max(1, int(round(val_fraction * len(idx))))
        n_val = min(n_val, len(idx) - 1)  # never leave a device out of train
        val_parts.append(rng.choice(idx, size=n_val, replace=False))
    val_idx = np.sort(np.concatenate(val_parts))
    mask = np.ones(len(y), dtype=bool)
    mask[val_idx] = False
    train_idx = np.where(mask)[0]
    assert len(np.unique(y[val_idx])) == N_DEVICES, "a device is missing from val"
    assert len(np.unique(y[train_idx])) == N_DEVICES, "a device is missing from train"
    assert not set(train_idx) & set(val_idx)
    return train_idx, val_idx


# ---------------------------------------------------------------------------
# Step 5 -- training (one fixed config; identical for every mix and seed)
# ---------------------------------------------------------------------------

TRAIN_CONFIG = dict(
    optimizer="Adam", lr=_LR, scheduler="cosine",
    early_stop="val_loss", patience=_EARLY_STOP_PATIENCE, max_epochs=_N_EPOCHS,
    val_fraction=_VAL_FRACTION, batch_size=_BATCH_SIZE,
    grad_clip_norm=_GRAD_CLIP_NORM,
    grad_clip_selection="mean best-val-loss with zero divergent seeds over "
                        "{none,8,5,2,1}; training-pool criteria only",
)


@torch.no_grad()
def _batched_logits(model, x, batch=512):
    model.eval()
    out = []
    for s in range(0, len(x), batch):
        out.append(model(x[s : s + batch].to(_DEVICE)).float().cpu())
    return torch.cat(out)


def train_cnn(x_train, y_train, seed: int, quiet: bool = False) -> dict:
    """Train on the given pool. Never sees test data -- evaluation is a
    separate call, so the contamination guard has a single choke point."""
    torch.manual_seed(seed)
    np.random.seed(seed)

    tr_idx, val_idx = stratified_train_val_split(y_train, _VAL_FRACTION, seed)
    x_tr, y_tr = x_train[tr_idx], y_train[tr_idx]
    x_val, y_val = x_train[val_idx], y_train[val_idx]
    mu, sigma = float(x_tr.mean()), float(x_tr.std()) + 1e-8

    xt = torch.from_numpy((x_tr - mu) / sigma).unsqueeze(1).float()
    yt = torch.from_numpy(y_tr).long()
    xval = torch.from_numpy((x_val - mu) / sigma).unsqueeze(1).float()
    yval = torch.from_numpy(y_val).long().to(_DEVICE)

    # Resident on-device for the whole run: ~380 MB at N_TRAIN=15000, which
    # removes the per-batch host->device copy that dominated the CPU-only
    # timings in E4b.
    xt = xt.to(_DEVICE)
    yt = yt.to(_DEVICE)
    xval_d = xval.to(_DEVICE)

    model = _LightCNN(N_DEVICES).to(_DEVICE)  # fixed 30; never read from test
    opt = torch.optim.Adam(model.parameters(), lr=_LR)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=_N_EPOCHS)
    # If T_max lagged _N_EPOCHS the tail of the run would train at ~0 LR.
    assert sched.T_max == _N_EPOCHS == TRAIN_CONFIG["max_epochs"], (
        sched.T_max, _N_EPOCHS, TRAIN_CONFIG["max_epochs"])

    n = xt.shape[0]
    best_val_loss, best_state, best_epoch = float("inf"), None, 0
    no_improve, epoch = 0, 0
    n_clipped = 0
    t0 = time.time()
    for epoch in range(_N_EPOCHS):
        model.train()
        perm = torch.randperm(n, device=_DEVICE)
        total = 0.0
        for start in range(0, n, _BATCH_SIZE):
            b = perm[start : start + _BATCH_SIZE]
            opt.zero_grad(set_to_none=True)
            loss = F.cross_entropy(model(xt[b]), yt[b])
            loss.backward()
            # fix (3) -- identical for every mix and seed
            gn = torch.nn.utils.clip_grad_norm_(model.parameters(), _GRAD_CLIP_NORM)
            if float(gn) > _GRAD_CLIP_NORM:
                n_clipped += 1
            opt.step()
            total += float(loss.detach()) * len(b)
        train_loss = total / n

        model.eval()
        with torch.no_grad():
            vl = model(xval_d)
            val_loss = float(F.cross_entropy(vl, yval))
            val_acc = float((vl.argmax(1) == yval).float().mean())
        sched.step()

        if val_loss < best_val_loss:
            best_val_loss, best_epoch = val_loss, epoch + 1
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            no_improve = 0
        else:
            no_improve += 1
        if not quiet and (epoch == 0 or (epoch + 1) % 10 == 0):
            print(f"    epoch {epoch+1:3d}/{_N_EPOCHS} train={train_loss:.4f} "
                  f"val={val_loss:.4f} val_acc={val_acc:.4f}")
        if no_improve >= _EARLY_STOP_PATIENCE:
            break

    model.load_state_dict(best_state)
    return {
        "model": model, "mu": mu, "sigma": sigma,
        "epochs_run": epoch + 1, "best_epoch": best_epoch,
        "best_val_loss": best_val_loss, "train_time_sec": time.time() - t0,
        "n_train": int(n), "grad_clip_hits": n_clipped,
        "diverged": bool(best_val_loss > np.log(N_DEVICES)),
    }


def _eval_metrics(probs, preds, y_true, n_classes=N_DEVICES, n_bins=15) -> dict:
    acc = float(np.mean(preds == y_true))
    prec, rec, f1, _ = precision_recall_fscore_support(
        y_true, preds, average="macro", zero_division=0)
    y_bin = label_binarize(y_true, classes=np.arange(n_classes))
    aucs = []
    for c in range(n_classes):
        fpr, tpr, _ = roc_curve(y_bin[:, c], probs[:, c])
        aucs.append(float(np.trapezoid(tpr, fpr)))
    conf = probs.max(axis=1)
    correct = (preds == y_true).astype(float)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        m = (conf > edges[i]) & (conf <= edges[i + 1])
        if m.sum():
            ece += (m.sum() / len(conf)) * abs(correct[m].mean() - conf[m].mean())
    brier = float(np.mean(np.sum((probs - y_bin) ** 2, axis=1)))
    return {"accuracy": acc, "precision_macro": float(prec),
            "recall_macro": float(rec), "f1_macro": float(f1),
            "auroc_macro": float(np.mean(aucs)), "ece": float(ece), "brier": brier}


def evaluate_on_real_test(fit: dict, x_test_spec, y_test) -> dict:
    x = torch.from_numpy((np.asarray(x_test_spec) - fit["mu"]) / fit["sigma"]).unsqueeze(1).float()
    logits = _batched_logits(fit["model"], x)
    probs = torch.softmax(logits, dim=1).numpy()
    return _eval_metrics(probs, probs.argmax(1), y_test)


# ---------------------------------------------------------------------------
# Step 2 -- realism gate
# ---------------------------------------------------------------------------


def realism_gate(real_ranges, gen, locked_test, y_test, real_train_acc,
                 packets_per_device=100, seed=0, alpha=0.01) -> dict:
    """Part A: synthetic CFO parameters lie inside the real measured range.
    Part B: a synthetic-only model must beat chance on the REAL test set
    (one-sided binomial test, not the guide's `> 0.033`, which sits below
    chance = 1/30 = 0.03333 and would pass a pure-noise generator) and stay
    below real-train accuracy (too-easy check).
    Part C: the synthetic fingerprint must survive the same preprocessing the
    real capture applied -- else Part B cannot pass for reasons unrelated to
    realism. See module docstring, deviation (1)."""
    out = {}
    iq, labels, cfo = gen.generate(packets_per_device=packets_per_device)

    # --- Part A ---
    assert cfo.min() >= real_ranges["cfo_min"] - 1e-6
    assert cfo.max() <= real_ranges["cfo_max"] + 1e-6
    print("Part A PASS: synthetic CFO within real measured range.")
    out["part_a_pass"] = True

    # --- Part C: post-compensation fingerprint alignment ---
    est = estimate_cfo_dechirp(iq[:600])
    dev_span = float(pd.Series(est).groupby(labels[:600]).mean().agg(lambda s: s.max() - s.min()))
    out["synth_recoverable_cfo_span_hz"] = dev_span
    print(f"Part C: synthetic recoverable per-device CFO span = {dev_span:.1f} Hz "
          f"(real IQ: 65.1 Hz; real CFO metadata field: 2544.5 Hz)")
    # real IQ's own per-device span of recoverable CFO is 48.8-65.1 Hz
    # depending on probe size; allow 3x headroom, still ~40x below the
    # uncompensated generator's 2380 Hz.
    out["part_c_pass"] = bool(dev_span < 200.0)
    print(f"Part C {'PASS' if out['part_c_pass'] else 'FAIL'}: synthetic sits in the "
          "same post-CFO-compensation space as the real capture."
          if out["part_c_pass"] else
          "Part C FAIL: synthetic carries a carrier offset the real IQ does not.")

    # --- Part B ---
    xsyn = _channel_independent_spectrogram(h5_layout_to_iq(gen.to_h5_layout(iq)))
    fit = train_cnn(xsyn, labels - 1, seed=seed, quiet=True)
    with locked_test.unlock("realism gate Part B: synthetic-only eval"):
        m = evaluate_on_real_test(fit, locked_test.spec, y_test)
    acc = m["accuracy"]
    n_test = len(y_test)
    bt = binomtest(int(round(acc * n_test)), n_test, CHANCE, alternative="greater")
    out.update({"part_b_acc": acc, "part_b_p_value": float(bt.pvalue),
                "part_b_auroc": m["auroc_macro"], "chance": CHANCE,
                "real_train_acc": real_train_acc})
    print(f"Part B: synthetic-only real-test acc = {acc:.4f} "
          f"(chance {CHANCE:.4f}, binomial p={bt.pvalue:.3g}, AUROC {m['auroc_macro']:.3f})")
    above = bt.pvalue < alpha
    below = acc < real_train_acc
    out["part_b_above_chance"] = bool(above)
    out["part_b_below_real"] = bool(below)
    out["part_b_pass"] = bool(above and below)
    if not above:
        print(f"Part B FAIL (low side): not above chance at alpha={alpha}. "
              "Generator carries no fingerprint that transfers to real data.")
    elif not below:
        print("Part B FAIL (high side): synthetic-only >= real-train accuracy -- "
              "data too easy. Lower the SNR range / raise phase noise and regenerate.")
    else:
        print("Part B PASS: synthetic is realistic (above chance, below real).")
    out["pass"] = bool(out["part_a_pass"] and out["part_b_pass"] and out["part_c_pass"])
    return out


# ---------------------------------------------------------------------------
# Step 4 -- build the mixes (constant total size)
# ---------------------------------------------------------------------------


def build_mix(f: float, real_spec, real_labels, synth_spec, synth_labels, seed: int):
    """Constant N_TRAIN; only the real/synthetic ratio varies. Both halves
    are stratified by device, so every mix has a balanced 30-class pool."""
    n_syn = int(round(f * N_TRAIN))
    n_real = N_TRAIN - n_syn  # exact complement; avoids round() drift off N_TRAIN
    parts_x, parts_y = [], []
    if n_real:
        i = stratified_indices(real_labels, n_real, seed)
        parts_x.append(np.asarray(real_spec[i])); parts_y.append(real_labels[i])
    if n_syn:
        j = stratified_indices(synth_labels, n_syn, seed + 1000)
        parts_x.append(np.asarray(synth_spec[j])); parts_y.append(synth_labels[j])
    x = np.concatenate(parts_x); y = np.concatenate(parts_y)
    assert len(x) == N_TRAIN, (len(x), N_TRAIN)
    # No pre-shuffle: the val split is now a function of (labels, seed) rather
    # than row order, and train_cnn draws a fresh randperm every epoch.
    return x, y, n_real, n_syn


# ---------------------------------------------------------------------------
# CFO RandomForest reference line (dataset-provided CFO field)
# ---------------------------------------------------------------------------


def cfo_baseline(cfo_train, y_train, locked_test, y_test, seed=0) -> dict:
    scaler = StandardScaler()
    xtr = scaler.fit_transform(cfo_train.reshape(-1, 1))
    clf = RandomForestClassifier(n_estimators=200, random_state=seed, n_jobs=-1)
    clf.fit(xtr, y_train)
    with locked_test.unlock("CFO baseline reference line"):
        xte = scaler.transform(locked_test.cfo.reshape(-1, 1))
    probs = clf.predict_proba(xte)
    assert list(clf.classes_) == list(range(N_DEVICES))
    return _eval_metrics(probs, probs.argmax(1), y_test)


# ---------------------------------------------------------------------------
# Step 6 -- run every mix, evaluate on the same real test set
# ---------------------------------------------------------------------------


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gate-only", action="store_true")
    ap.add_argument("--no-compensate", action="store_true",
                    help="run the generator exactly as the guide specifies "
                         "(no receiver-side CFO compensation)")
    ap.add_argument("--tag", default=None)
    args = ap.parse_args()

    compensate = not args.no_compensate
    tag = args.tag or ("compensated" if compensate else "guide_verbatim")
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    _PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"device={_DEVICE}  variant={tag}  N_TRAIN={N_TRAIN}  seeds={SEEDS}")

    # --- Step 0 ---
    print("\n=== STEP 0: measure real impairment ranges ===")
    real_ranges = measure_real_ranges(_TRAIN_H5)
    residual = measure_post_compensation_residual(_TRAIN_H5) if compensate else None

    # --- Step 3: lock the real test set FIRST ---
    print("\n=== STEP 3: lock the real test set ===")
    test_payload = load_real_h5(_TEST_H5)
    test_payload["spec"] = None  # filled below, still behind the guard
    locked = LockedTestSet(test_payload)
    assert locked.n_packets_unguarded() == 12000, locked.n_packets_unguarded()
    print(f"real test set locked: {locked.n_packets_unguarded()} packets, "
          "readable only inside unlock() blocks")
    try:
        _ = locked.label
        raise AssertionError("guard did not fire")
    except RuntimeError as e:
        print(f"guard verified: {str(e)[:80]}...")

    # test spectrograms are precomputed once (a transform of test inputs, no
    # labels involved) and stored behind the same guard
    t0 = time.time()
    test_payload["spec"] = _cached_spectrogram(
        "real_test_spec", lambda: test_payload["iq"])
    y_test = test_payload["label"] - 1
    print(f"test spectrograms ready in {time.time()-t0:.1f}s")

    # --- real train pool ---
    print("\n=== real training pool ===")
    train = load_real_h5(_TRAIN_H5)
    real_pool_idx = stratified_indices(train["label"], N_TRAIN, seed=777)
    real_spec = _cached_spectrogram(
        "real_train_pool_spec", lambda: train["iq"][real_pool_idx])
    real_labels = train["label"][real_pool_idx]
    print(f"real pool: {real_spec.shape}, {len(np.unique(real_labels))} devices")

    results, gate_records = [], {}
    for seed in SEEDS:
        gen = SyntheticLoRaGenerator(real_ranges, seed=GEN_SEED_BASE + seed,
                                     compensate_cfo_out=compensate,
                                     residual=residual)
        synth_spec = _cached_spectrogram(
            f"synth_{tag}_seed{seed}_spec",
            lambda g=gen: h5_layout_to_iq(
                g.to_h5_layout(g.generate(N_TRAIN // N_DEVICES)[0])))
        synth_labels = np.repeat(np.arange(1, N_DEVICES + 1), N_TRAIN // N_DEVICES)
        assert len(synth_labels) == len(synth_spec)

        for f in SYNTH_FRACTIONS:
            x, y, n_real, n_syn = build_mix(
                f, real_spec, real_labels, synth_spec, synth_labels, seed)
            print(f"\n[mix f={f:.1f} seed={seed}] real={n_real} synth={n_syn}")
            fit = train_cnn(x, y - 1, seed=seed)
            with locked.unlock(f"final eval mix f={f} seed={seed}"):
                m = evaluate_on_real_test(fit, locked.spec, y_test)
            row = {"synth_fraction": f, "seed": seed, "n_real": n_real,
                   "n_synth": n_syn, "epochs_run": fit["epochs_run"],
                   "best_val_loss": fit["best_val_loss"],
                   "diverged": fit["diverged"],
                   "grad_clip_hits": fit["grad_clip_hits"],
                   "train_time_sec": round(fit["train_time_sec"], 1), **m}
            results.append(row)
            print(f"  -> acc={m['accuracy']:.4f} auroc={m['auroc_macro']:.4f} "
                  f"ece={m['ece']:.4f} ({fit['epochs_run']} ep, "
                  f"{fit['train_time_sec']:.0f}s, diverged={fit['diverged']})")
            del fit
            if _DEVICE.type == "mps":
                torch.mps.empty_cache()

        if seed == SEEDS[0]:
            # run after f=0.0 so real_train_acc (the gate's too-easy ceiling)
            # is an actually measured number, not a guess
            print("\n=== STEP 2: realism gate ===")
            real_only = [r for r in results if r["synth_fraction"] == 0.0]
            gate_records = realism_gate(
                real_ranges, gen, locked, y_test,
                real_train_acc=float(np.mean([r["accuracy"] for r in real_only])),
                seed=seed)

    df = pd.DataFrame(results)
    df.to_csv(_OUT_DIR / f"ratio_ablation_results_{tag}.csv", index=False)

    print("\n=== CFO RandomForest reference ===")
    cfo_ref = cfo_baseline(train["cfo"][real_pool_idx], real_labels - 1, locked, y_test)
    print(f"CFO baseline: acc={cfo_ref['accuracy']:.4f} auroc={cfo_ref['auroc_macro']:.4f}")

    agg = df.groupby("synth_fraction").agg(
        accuracy_mean=("accuracy", "mean"), accuracy_std=("accuracy", "std"),
        auroc_mean=("auroc_macro", "mean"), auroc_std=("auroc_macro", "std"),
        ece_mean=("ece", "mean"), n_diverged=("diverged", "sum"),
    ).reset_index()
    agg.to_csv(_OUT_DIR / f"ratio_ablation_summary_{tag}.csv", index=False)
    print("\n" + agg.to_string(index=False))

    summary = {
        "variant": tag, "compensate_cfo": compensate,
        "n_train_constant": N_TRAIN, "synth_fractions": SYNTH_FRACTIONS,
        "seeds": SEEDS, "device": str(_DEVICE),
        "train_config": TRAIN_CONFIG,
        "real_ranges": real_ranges,
        "real_post_compensation_residual": residual,
        "realism_gate": gate_records,
        "cfo_baseline_reference": cfo_ref,
        "per_fraction": agg.to_dict(orient="records"),
        "n_diverged_total": int(df["diverged"].sum()),
        "test_access_log_len": len(locked.access_log),
    }
    (_OUT_DIR / f"E4c_summary_{tag}.json").write_text(json.dumps(summary, indent=2))
    print(f"\nwrote {_OUT_DIR}/E4c_summary_{tag}.json")
    print(f"test set was unlocked {len(locked.access_log)} times "
          f"(expected {len(SYNTH_FRACTIONS)*len(SEEDS)} evals + 1 gate + 1 CFO baseline)")


if __name__ == "__main__":
    main()
