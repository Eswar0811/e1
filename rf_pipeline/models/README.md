# rf_pipeline/models

Phase F6. Requires `torch`/`torchvision` (`pip install -e '.[rf]'`) — unlike
every module up to `features`, this subpackage imports them unguarded at
module load time, since there's nothing useful to do here without them.

| `architecture` | Class | Notes |
|---|---|---|
| `baseline_cnn` | `BaselineCNN` | 4 stride-2 conv blocks (32/64/128/256 channels) |
| `lightweight_cnn` | `LightweightCNN` | 3 depthwise-separable blocks (16/32/64) — far fewer parameters |
| `resnet18` | `ResNet18Backbone` | `torchvision.models.resnet18` with `conv1` adapted to `input_channels`; `pretrained_backbone: true` loads ImageNet weights for every layer except the adapted stem |

All three accept any `(channels, H, W)` input — every `rf_pipeline.features`
extractor produces that uniform shape (raw IQ's height dim is 1) — via
strided convolutions plus `AdaptiveAvgPool2d(1)` before the classifier head,
so no architecture assumes a fixed spectrogram size.

## Example

```python
from rf_pipeline.models import create_model, count_parameters

model = create_model(cfg.model)
print(count_parameters(model))
```

`architecture`/`input_channels`/`num_classes`/`dropout`/`pretrained_backbone`
all come from `model.yaml` — `num_classes` should match the dataset's
label count (`len(build_label_index(recordings))`).
