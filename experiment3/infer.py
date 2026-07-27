"""Phase G5 -- single-spectrogram inference.

Given one spectrogram PNG and a trained checkpoint, predicts the source
LoRa node, its confidence score (C-phi), and the full per-class probability
distribution.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
import torchvision.transforms.functional as TF
from PIL import Image

from experiment3.cnn_model import build_model
from experiment3.confidence import rf_confidence
from experiment3.train import get_device

DEFAULT_CHECKPOINT = Path(__file__).parent / "runs" / "checkpoints" / "best_model.pt"


def load_checkpoint(checkpoint_path: str | Path, device: torch.device | None = None):
    """Load a trained model + its class mapping and config from a checkpoint file."""
    device = device or get_device("auto")
    checkpoint = torch.load(checkpoint_path, map_location=device, weights_only=False)

    config = checkpoint["config"]
    class_to_idx = checkpoint["class_to_idx"]
    idx_to_class = {v: k for k, v in class_to_idx.items()}

    model = build_model(config).to(device)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()

    return model, idx_to_class, config, device


def preprocess_image(image_path: str | Path, image_size: int, grayscale: bool) -> torch.Tensor:
    img = Image.open(image_path)
    img = img.convert("L") if grayscale else img.convert("RGB")
    img = img.resize((image_size, image_size), Image.BILINEAR)
    tensor = TF.to_tensor(img)
    return tensor.unsqueeze(0)  # add batch dim


def predict(
    image_path: str | Path,
    checkpoint_path: str | Path = DEFAULT_CHECKPOINT,
    model=None,
    idx_to_class: dict | None = None,
    config: dict | None = None,
    device: torch.device | None = None,
) -> dict:
    """Run inference on a single spectrogram image.

    Either pass ``checkpoint_path`` (loaded fresh) or a pre-loaded
    ``model``/``idx_to_class``/``config``/``device`` tuple (e.g. from
    ``load_checkpoint``) to avoid reloading weights per call.
    """
    if model is None:
        model, idx_to_class, config, device = load_checkpoint(checkpoint_path, device)

    image_tensor = preprocess_image(
        image_path,
        image_size=config.get("image_size", 128),
        grayscale=config.get("grayscale", True),
    ).to(device)

    with torch.no_grad():
        probabilities = model.predict_proba(image_tensor)[0]

    predicted_index = int(torch.argmax(probabilities).item())
    predicted_class = idx_to_class[predicted_index]
    confidence = rf_confidence(probabilities, class_index=predicted_index)

    class_probabilities = {
        idx_to_class[i]: float(probabilities[i].item()) for i in sorted(idx_to_class)
    }

    return {
        "image": str(image_path),
        "predicted_node": predicted_class,
        "predicted_index": predicted_index,
        "confidence": confidence,
        "class_probabilities": class_probabilities,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run inference on a single RF spectrogram.")
    parser.add_argument("--image", type=str, required=True, help="Path to a spectrogram PNG")
    parser.add_argument("--checkpoint", type=str, default=str(DEFAULT_CHECKPOINT), help="Path to a trained checkpoint")
    args = parser.parse_args()

    result = predict(args.image, args.checkpoint)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
