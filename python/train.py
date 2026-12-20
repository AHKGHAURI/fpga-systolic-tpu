"""Step 1: train the digit network (784 pixels -> 32 neurons -> 10 scores).

Run:     python train.py
Creates: ../build/float_weights.npz   (normal decimal weights)
"""
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torchvision.datasets import MNIST

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
HIDDEN = 32
EPOCHS = 25
BATCH = 128


def load_mnist(train):
    """Returns (images, labels). Pixels 0..255 become 0..127 whole numbers, so
    they fit a signed byte. The FPGA receives exactly these numbers."""
    data = MNIST(ROOT / "data", train=train, download=True)
    images = (data.data.numpy().reshape(-1, 784) >> 1).astype(np.int32)
    return images, data.targets.numpy()


def accuracy(model, x, y):
    model.eval()
    with torch.no_grad():
        return (model(x).argmax(1) == y).float().mean().item()


def main():
    torch.manual_seed(1)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    def to_tensors(images, labels):
        # PyTorch trains on decimals from 0 to 1.
        return (torch.tensor(images / 127, dtype=torch.float32, device=device),
                torch.tensor(labels, dtype=torch.long, device=device))

    x, y = to_tensors(*load_mnist(train=True))
    x_test, y_test = to_tensors(*load_mnist(train=False))
    # The last 6,000 training images are held back to watch progress.
    x_train, y_train, x_val, y_val = x[:54000], y[:54000], x[54000:], y[54000:]

    model = nn.Sequential(
        nn.Linear(784, HIDDEN),
        nn.ReLU(),
        nn.Linear(HIDDEN, 10),      # raw scores, highest one wins
    ).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    loss_fn = nn.CrossEntropyLoss()

    for epoch in range(1, EPOCHS + 1):
        model.train()
        total = 0.0
        for batch in torch.randperm(len(x_train), device=device).split(BATCH):
            loss = loss_fn(model(x_train[batch]), y_train[batch])  # forward
            optimizer.zero_grad()
            loss.backward()                                        # backward
            optimizer.step()                                       # update
            total += loss.item() * len(batch)
        print(f"Epoch {epoch:2}/{EPOCHS}  loss {total / len(x_train):.4f}  "
              f"held-back accuracy {accuracy(model, x_val, y_val):.2%}")

    print(f"\nAccuracy on 10,000 unseen test images: "
          f"{accuracy(model, x_test, y_test):.2%}")

    w1, b1, w2, b2 = [p.detach().cpu().numpy() for p in model.parameters()]
    BUILD.mkdir(exist_ok=True)
    np.savez(BUILD / "float_weights.npz", w1=w1, b1=b1, w2=w2, b2=b2)
    print("Saved", BUILD / "float_weights.npz")


if __name__ == "__main__":
    main()
