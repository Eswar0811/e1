"""Export utilities for synthetic SRAM datasets: NumPy, CSV, JSON, binary."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from puf_simulation.core.models import SRAMImage


def _stack(images: list[SRAMImage]) -> np.ndarray:
    return np.stack([img.bits for img in images])


def export_numpy(images: list[SRAMImage], path: Path) -> Path:
    """Save as a single ``.npy`` array of shape ``(len(images), num_bits)``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.save(path, _stack(images))
    return path


def export_csv(images: list[SRAMImage], path: Path) -> Path:
    """One row per boot: ``boot_index,temperature_c,voltage_v,aging_cycles,bits``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        fh.write("boot_index,temperature_c,voltage_v,aging_cycles,bits\n")
        for img in images:
            bitstring = "".join(str(b) for b in img.bits.tolist())
            fh.write(f"{img.boot_index},{img.temperature_c},{img.voltage_v},{img.aging_cycles},{bitstring}\n")
    return path


def export_json(images: list[SRAMImage], path: Path) -> Path:
    """Human-readable JSON: metadata + bit list per boot."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        {
            "boot_index": img.boot_index,
            "memory_size_bytes": img.memory_size_bytes,
            "seed": img.seed,
            "temperature_c": img.temperature_c,
            "voltage_v": img.voltage_v,
            "aging_cycles": img.aging_cycles,
            "source": img.source,
            "bits": img.bits.tolist(),
        }
        for img in images
    ]
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def export_binary(images: list[SRAMImage], path: Path) -> Path:
    """Raw packed-bit concatenation, one ``memory_size_bytes`` block per boot."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        for img in images:
            fh.write(img.to_bytes())
    return path


def load_numpy(path: Path, memory_size_bytes: int, seed: int) -> list[SRAMImage]:
    """Inverse of :func:`export_numpy`."""
    arr = np.load(Path(path))
    return [
        SRAMImage(bits=row.astype(np.uint8), memory_size_bytes=memory_size_bytes, boot_index=i, seed=seed)
        for i, row in enumerate(arr)
    ]
