#!/usr/bin/env python3
"""Train the handwritten-digit model used by sort_worksheets.py.

Downloads the public MNIST dataset (~12 MB) the first time, trains a small CNN
with augmentation for a few minutes on CPU, and writes digits_cnn.pt next to
this file. Only needs to run once.
"""
from pathlib import Path

import torch
from torch import nn
from torchvision import datasets, transforms

from digits import DigitNet

HERE = Path(__file__).resolve().parent


def main() -> None:
    torch.manual_seed(0)
    # Worksheet digits are photographed, slanted, and in pens of every thickness:
    # augment MNIST to look more like that.
    train_tf = transforms.Compose([
        transforms.RandomAffine(degrees=12, translate=(0.08, 0.08), scale=(0.85, 1.1), shear=10),
        transforms.ToTensor(),
        transforms.RandomApply([transforms.GaussianBlur(3, sigma=(0.1, 0.9))], p=0.3),
    ])
    root = HERE / ".build" / "mnist"
    train = datasets.MNIST(root, train=True, download=True, transform=train_tf)
    test = datasets.MNIST(root, train=False, download=True, transform=transforms.ToTensor())
    tl = torch.utils.data.DataLoader(train, batch_size=128, shuffle=True, num_workers=2)
    vl = torch.utils.data.DataLoader(test, batch_size=512)

    model = DigitNet()
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    epochs = 4
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3e-3, total_steps=epochs * len(tl))
    loss_fn = nn.CrossEntropyLoss(label_smoothing=0.05)
    for epoch in range(epochs):
        model.train()
        for x, y in tl:
            opt.zero_grad()
            loss_fn(model(x), y).backward()
            opt.step()
            sched.step()
        model.eval()
        correct = 0
        with torch.no_grad():
            for x, y in vl:
                correct += (model(x).argmax(1) == y).sum().item()
        print(f"epoch {epoch + 1}: test accuracy {correct / len(test):.4f}")
    torch.save(model.state_dict(), HERE / "digits_cnn.pt")
    print(f"saved {HERE / 'digits_cnn.pt'}")


if __name__ == "__main__":
    main()
