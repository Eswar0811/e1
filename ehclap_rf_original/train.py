import os
from pathlib import Path

import torch
import torch.nn as nn
from torch.optim import Adam
from torch.utils.data import DataLoader, random_split
from torchvision import datasets, transforms

from model import RFFCNN


# -----------------------
# Configuration
# -----------------------

DATA_DIR = Path("data")
WEIGHTS_DIR = Path("weights")
WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)

IMAGE_SIZE = 128      # <-- Add this line

BATCH_SIZE = 16
EPOCHS = 50
LEARNING_RATE = 0.001

if not DATA_DIR.exists():
    raise FileNotFoundError(
        f"Dataset directory '{DATA_DIR}' not found.\n"
        "Expected structure:\n"
        "data/\n"
        "  NODE01/\n"
        "  NODE02/\n"
        "  NODE03/\n"
    )

NUM_CLASSES = len([d for d in DATA_DIR.iterdir() if d.is_dir()])


# -----------------------
# Device
# -----------------------

if torch.backends.mps.is_available():
    device = torch.device("mps")
elif torch.cuda.is_available():
    device = torch.device("cuda")
else:
    device = torch.device("cpu")

print(f"\nUsing device: {device}")


# -----------------------
# Dataset
# -----------------------
IMAGE_SIZE = 128
transform = transforms.Compose([
    transforms.Grayscale(num_output_channels=1),
    transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.5], std=[0.5])
])

dataset = datasets.ImageFolder(
    root=str(DATA_DIR),
    transform=transform
)

print("\nDetected classes:")
print(dataset.class_to_idx)

train_size = int(0.8 * len(dataset))
val_size = len(dataset) - train_size

train_dataset, val_dataset = random_split(
    dataset,
    [train_size, val_size],
    generator=torch.Generator().manual_seed(42)
)

train_loader = DataLoader(
    train_dataset,
    batch_size=BATCH_SIZE,
    shuffle=True
)

val_loader = DataLoader(
    val_dataset,
    batch_size=BATCH_SIZE,
    shuffle=False
)


# -----------------------
# Model
# -----------------------

model = RFFCNN(num_classes=NUM_CLASSES).to(device)

criterion = nn.CrossEntropyLoss()

optimizer = Adam(
    model.parameters(),
    lr=LEARNING_RATE
)

scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
    optimizer,
    mode="min",
    factor=0.5,
    patience=5,
)


# -----------------------
# Validation
# -----------------------

def evaluate():

    model.eval()

    total_loss = 0
    correct = 0
    total = 0

    with torch.no_grad():

        for images, labels in val_loader:

            images = images.to(device)
            labels = labels.to(device)

            outputs = model(images)

            loss = criterion(outputs, labels)

            total_loss += loss.item()

            _, predicted = outputs.max(1)

            correct += predicted.eq(labels).sum().item()

            total += labels.size(0)

    accuracy = 100.0 * correct / total

    return total_loss / len(val_loader), accuracy


# -----------------------
# Training
# -----------------------

best_accuracy = 0.0

for epoch in range(EPOCHS):

    model.train()

    running_loss = 0

    correct = 0
    total = 0

    for images, labels in train_loader:

        images = images.to(device)
        labels = labels.to(device)

        optimizer.zero_grad()

        outputs = model(images)

        loss = criterion(outputs, labels)

        loss.backward()

        optimizer.step()

        running_loss += loss.item()

        _, predicted = outputs.max(1)

        correct += predicted.eq(labels).sum().item()

        total += labels.size(0)

    train_loss = running_loss / len(train_loader)

    train_acc = 100.0 * correct / total

    val_loss, val_acc = evaluate()

    scheduler.step(val_loss)

    print(
        f"Epoch {epoch+1:03d}/{EPOCHS} | "
        f"Train Loss {train_loss:.4f} | "
        f"Train Acc {train_acc:.2f}% | "
        f"Val Loss {val_loss:.4f} | "
        f"Val Acc {val_acc:.2f}%"
    )

    if val_acc > best_accuracy:

        best_accuracy = val_acc

        torch.save(
            model.state_dict(),
            WEIGHTS_DIR / "best_model.pth"
        )

        print("Best model saved.")

print("\nTraining Finished")
print(f"Best Validation Accuracy: {best_accuracy:.2f}%")