"""Phase G1 -- dataset loading for RF fingerprint spectrograms.

Reads the spectrogram PNGs produced by Phase F
(``ehclap_rf_original/rf_preprocess.py``) without modifying that code or its
output layout. Two input layouts are supported and auto-detected per class
directory:

    dataset_root/node1/*.png                       (flat layout)
    dataset_root/node1_dataset/spectrograms/*.png   (Phase F output layout)

Each top-level node directory becomes one class; the class index is the
position of the node name in ``class_names`` (default sorted order).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

import yaml
from PIL import Image
from torch.utils.data import DataLoader, Dataset

IMAGE_EXTENSIONS = (".png",)


def load_config(path: str | Path) -> dict:
    """Load a YAML config file into a plain dict."""
    with open(path) as f:
        return yaml.safe_load(f)


def _class_name_from_dir(dir_name: str) -> str:
    if dir_name.endswith("_dataset"):
        return dir_name[: -len("_dataset")]
    return dir_name


def _spectrogram_dir_for(class_dir: Path) -> Path:
    """Return the directory that actually holds PNGs for one class dir.

    Phase F writes spectrograms into a ``spectrograms/`` subfolder; a flat
    layout stores PNGs directly in the class directory.
    """
    nested = class_dir / "spectrograms"
    if nested.is_dir():
        return nested
    return class_dir


def discover_node_dirs(dataset_root: str | Path, class_names: list[str] | None = None) -> dict[str, Path]:
    """Map class name -> image directory, for every node folder found.

    If ``class_names`` is given, only those classes are kept (and the
    result preserves that order via the caller's downstream indexing).
    Raises FileNotFoundError / ValueError on missing or empty datasets.
    """
    root = Path(dataset_root)
    if not root.is_dir():
        raise FileNotFoundError(f"Dataset root not found: {root}")

    found: dict[str, Path] = {}
    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        cls = _class_name_from_dir(entry.name)
        if class_names is not None and cls not in class_names:
            continue
        image_dir = _spectrogram_dir_for(entry)
        if not image_dir.is_dir():
            continue
        found[cls] = image_dir

    if class_names is not None:
        missing = [c for c in class_names if c not in found]
        if missing:
            raise FileNotFoundError(f"Could not find dataset directories for classes {missing} under {root}")

    if not found:
        raise FileNotFoundError(f"No node/class directories discovered under {root}")

    return found


def list_images(image_dir: Path) -> list[Path]:
    files = [p for p in sorted(image_dir.iterdir()) if p.suffix.lower() in IMAGE_EXTENSIONS]
    return files


@dataclass
class Sample:
    path: Path
    label: int
    class_name: str


def build_samples(
    dataset_root: str | Path, class_names: list[str] | None = None
) -> tuple[list[Sample], dict[str, int]]:
    """Discover every (image, label) pair under ``dataset_root``.

    Returns the sample list plus the class_name -> label index mapping used
    to build it (sorted class name order if ``class_names`` is not given).
    """
    node_dirs = discover_node_dirs(dataset_root, class_names)
    ordered_classes = class_names if class_names is not None else sorted(node_dirs)
    class_to_idx = {cls: idx for idx, cls in enumerate(ordered_classes)}

    samples: list[Sample] = []
    for cls in ordered_classes:
        image_dir = node_dirs[cls]
        images = list_images(image_dir)
        if not images:
            raise FileNotFoundError(f"No PNG spectrograms found for class '{cls}' in {image_dir}")
        label = class_to_idx[cls]
        samples.extend(Sample(path=p, label=label, class_name=cls) for p in images)

    return samples, class_to_idx


def stratified_split(
    samples: list[Sample],
    train_ratio: float,
    val_ratio: float,
    test_ratio: float,
    seed: int = 42,
) -> tuple[list[Sample], list[Sample], list[Sample]]:
    """Split samples into train/val/test, preserving per-class proportions.

    Each class is shuffled and sliced independently so that small, unequal
    per-class counts still yield every split (when the class has enough
    samples) rather than being dominated by rounding.
    """
    total = train_ratio + val_ratio + test_ratio
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"Split ratios must sum to 1.0, got {total}")

    by_class: dict[int, list[Sample]] = {}
    for s in samples:
        by_class.setdefault(s.label, []).append(s)

    rng = random.Random(seed)
    train: list[Sample] = []
    val: list[Sample] = []
    test: list[Sample] = []

    for label, group in by_class.items():
        group = group[:]
        rng.shuffle(group)
        n = len(group)

        n_test = round(n * test_ratio)
        n_val = round(n * val_ratio)
        n_test = min(n_test, n)
        n_val = min(n_val, n - n_test)
        n_train = n - n_val - n_test

        # Guarantee at least one sample per non-zero-ratio split when there
        # is enough data to give without starving train.
        if n >= 3:
            if val_ratio > 0 and n_val == 0:
                n_val = 1
                n_train = max(0, n_train - 1)
            if test_ratio > 0 and n_test == 0:
                n_test = 1
                n_train = max(0, n_train - 1)

        train.extend(group[:n_train])
        val.extend(group[n_train : n_train + n_val])
        test.extend(group[n_train + n_val : n_train + n_val + n_test])

    return train, val, test


class RFSpectrogramDataset(Dataset):
    """PyTorch Dataset over RF spectrogram PNGs, normalized to [0, 1]."""

    def __init__(
        self,
        samples: list[Sample],
        image_size: int = 128,
        grayscale: bool = True,
    ):
        self.samples = samples
        self.image_size = image_size
        self.grayscale = grayscale

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int):
        import torch
        import torchvision.transforms.functional as TF

        sample = self.samples[idx]
        img = Image.open(sample.path)
        img = img.convert("L") if self.grayscale else img.convert("RGB")
        img = img.resize((self.image_size, self.image_size), Image.BILINEAR)

        tensor = TF.to_tensor(img)  # float32 in [0, 1], shape (C, H, W)
        return tensor, torch.tensor(sample.label, dtype=torch.long)


def compute_class_weights(samples: list[Sample], num_classes: int) -> list[float]:
    """Inverse-frequency class weights for ``nn.CrossEntropyLoss(weight=...)``.

    ``weight_c = N / (num_classes * count_c)``, so a class with the average
    count gets weight 1.0, a rarer class gets a proportionally larger
    weight, and a class with zero samples in this split gets weight 0.0
    (rather than dividing by zero) since it contributes no loss anyway.
    """
    counts = [0] * num_classes
    for s in samples:
        counts[s.label] += 1
    total = len(samples)
    return [(total / (num_classes * count)) if count > 0 else 0.0 for count in counts]


def load_dataset_splits(
    dataset_root: str | Path,
    class_names: list[str] | None = None,
    image_size: int = 128,
    grayscale: bool = True,
    train_ratio: float = 0.7,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
) -> tuple[dict[str, RFSpectrogramDataset], dict[str, int]]:
    """Build train/val/test RFSpectrogramDataset objects from Phase F output."""
    samples, class_to_idx = build_samples(dataset_root, class_names)
    train_s, val_s, test_s = stratified_split(samples, train_ratio, val_ratio, test_ratio, seed)

    splits = {
        "train": RFSpectrogramDataset(train_s, image_size, grayscale),
        "val": RFSpectrogramDataset(val_s, image_size, grayscale),
        "test": RFSpectrogramDataset(test_s, image_size, grayscale),
    }
    return splits, class_to_idx


def get_dataloaders(
    splits: dict[str, RFSpectrogramDataset],
    batch_size: int = 8,
    num_workers: int = 0,
) -> dict[str, DataLoader]:
    """Wrap each split Dataset in a DataLoader (train shuffled, others not)."""
    loaders = {}
    for name, ds in splits.items():
        loaders[name] = DataLoader(
            ds,
            batch_size=batch_size,
            shuffle=(name == "train"),
            num_workers=num_workers,
            drop_last=False,
        )
    return loaders
