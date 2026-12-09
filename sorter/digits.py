"""Read a short handwritten number (1–2 digits) from a cropped answer blank."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy import ndimage
from torch import nn

HERE = Path(__file__).resolve().parent
WEIGHTS = HERE / "digits_cnn.pt"


class DigitNet(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(1, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(),
            nn.Conv2d(32, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(), nn.MaxPool2d(2),
            nn.Conv2d(32, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(),
            nn.Conv2d(64, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(), nn.MaxPool2d(2),
            nn.Flatten(), nn.Dropout(0.3),
            nn.Linear(64 * 7 * 7, 128), nn.ReLU(), nn.Dropout(0.3),
            nn.Linear(128, 10),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


@lru_cache(maxsize=1)
def model() -> DigitNet:
    if not WEIGHTS.exists():
        raise FileNotFoundError(f"{WEIGHTS} is missing: run train_digits.py once first.")
    m = DigitNet()
    m.load_state_dict(torch.load(WEIGHTS, map_location="cpu", weights_only=True))
    m.eval()
    torch.set_num_threads(1)
    return m


@dataclass
class Reading:
    value: int | None      # None if blank or unreadable
    prob: float            # model's confidence in the whole number (0..1)
    blank: bool = False
    note: str = ""


def _ink(rgb: np.ndarray) -> np.ndarray:
    """0..1 ink darkness, independent of paper shading and pen colour."""
    gray = rgb.min(axis=2).astype(np.float32)   # red/blue pen shows up dark too
    k = max(15, int(min(gray.shape) * 0.6)) | 1
    background = ndimage.grey_closing(gray, size=(k // 3 | 1, k))
    background = ndimage.uniform_filter(background, size=9)
    ink = np.clip(background - gray, 0, None)
    return ink / 255.0


def _to_mnist(mask: np.ndarray, ink: np.ndarray, dilate: int) -> np.ndarray:
    """Crop one digit and lay it out the way MNIST does (20px box, centered by mass, 28x28)."""
    ys, xs = np.nonzero(mask)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    patch = np.where(mask, np.clip(ink * 3, 0, 1), 0)[y0:y1, x0:x1]
    h, w = patch.shape
    s = 20.0 / max(h, w)
    im = Image.fromarray((patch * 255).astype(np.uint8)).resize(
        (max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    a = np.asarray(im, dtype=np.float32) / 255.0
    if dilate:
        a = ndimage.grey_dilation(a, size=(dilate + 1, dilate + 1))
    a = np.clip(a / max(a.max(), 1e-6), 0, 1)
    out = np.zeros((28, 28), np.float32)
    oy, ox = (28 - a.shape[0]) // 2, (28 - a.shape[1]) // 2
    out[oy:oy + a.shape[0], ox:ox + a.shape[1]] = a
    cy, cx = ndimage.center_of_mass(out)
    return ndimage.shift(out, (14 - cy, 14 - cx), order=1, mode="constant")


def _classify(mask: np.ndarray, ink: np.ndarray) -> np.ndarray:
    """Average class probabilities over a few stroke thicknesses."""
    batch = np.stack([_to_mnist(mask, ink, d) for d in (0, 1, 2)])
    with torch.no_grad():
        p = torch.softmax(model()(torch.from_numpy(batch)[:, None]), dim=1).mean(0)
    return p.numpy()


def _erase_line(mask: np.ndarray, line: np.ndarray):
    """Erase one printed line from mask, in place, without cutting the digits.

    Fits the line's path, then in each column removes only the thin run of ink
    lying on it. Where a pen stroke crosses or rests on the line the run is
    thicker, and is kept so the digit stays in one piece.
    Returns (mean y, x start, x end) of the line, or Nones if it isn't one.
    """
    ys, xs = np.nonzero(line)
    if len(xs) < 10:
        return None, None, None
    slope, icept = np.polyfit(xs, ys, 1)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    runs = []
    for x in range(x0, x1):
        yc = int(round(slope * x + icept))
        col = mask[:, x]
        if not (0 <= yc < len(col)) or not col[yc]:
            runs.append(None)
            continue
        a = yc
        while a > 0 and col[a - 1]:
            a -= 1
        b = yc
        while b + 1 < len(col) and col[b + 1]:
            b += 1
        runs.append((a, b))
    lengths = [b - a + 1 for r in runs if r for a, b in [r]]
    if not lengths:
        return None, None, None
    thick = float(np.median(lengths))
    for x, r in zip(range(x0, x1), runs):
        if r and (r[1] - r[0] + 1) <= 1.8 * thick + 1:
            mask[r[0]:r[1] + 1, x] = False
    return float(slope * (x0 + x1) / 2 + icept), x0, x1


def read_number(png: Path, label_top: float, label_bottom: float) -> Reading:
    """Read the number in a crop of an answer blank.

    label_top / label_bottom: where the printed label's text sits in the crop,
    as fractions of crop height. Handwriting rests on the blank's underline,
    which is level with the bottom of the label.
    """
    rgb = np.asarray(Image.open(png).convert("RGB"))
    H, W = rgb.shape[:2]
    lt, lb = label_top * H, label_bottom * H
    lh = max(lb - lt, 4.0)

    ink = _ink(rgb)
    thresh = max(0.10, float(np.percentile(ink, 99)) * 0.35)
    mask = ink > thresh

    # Find and remove the printed underlines: long horizontal runs. Thicken the ink
    # vertically first so a line that is slightly tilted in the photo still reads
    # as one run. Requiring a long run keeps the crossbar of a 7 from counting.
    tall = ndimage.binary_dilation(mask, structure=np.ones((max(3, int(lh * 0.25)) | 1, 1)))
    lines = ndimage.binary_opening(tall, structure=np.ones((1, max(int(W * 0.3), 8))))
    found = []  # (y, x0, x1) of each underline
    lab, _ = ndimage.label(lines)
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        y, x0, x1 = _erase_line(mask, (lab == i) & mask)
        if y is not None:
            found.append((y, x0, x1))
    mask = ndimage.binary_closing(mask, structure=np.ones((2, 2)))

    # This blank's underline is the one level with the bottom of the label.
    below = [f for f in found if abs(f[0] - lb) < 1.2 * lh]
    if below:
        line_y, lx0, lx1 = min(below, key=lambda f: abs(f[0] - lb))
    else:
        line_y, lx0, lx1 = lb, 0, W
    above = [f[0] for f in found if f[0] < line_y - 0.5 * lh]
    top = max(above) if above else max(0.0, line_y - 2.0 * lh)
    gap = line_y - top
    span = lx1 - lx0
    x_lo, x_hi = lx0 - 0.25 * span, lx1 + 0.25 * span

    labels, n = ndimage.label(mask, structure=np.ones((3, 3)))
    boxes = ndimage.find_objects(labels)
    min_area = (0.08 * gap) ** 2
    parts = []
    for i, sl in enumerate(boxes, 1):
        area = int((labels[sl] == i).sum())
        y0, y1 = sl[0].start, sl[0].stop
        x0, x1 = sl[1].start, sl[1].stop
        cy, cx = (y0 + y1) / 2, (x0 + x1) / 2
        if area < min_area:
            continue
        # Handwriting for this blank sits on its underline: centred between the
        # line above and this one, not over by the name or the next blank.
        if not (top < cy < line_y + 0.15 * gap and y1 > top + 0.35 * gap):
            continue
        if not (x_lo < cx < x_hi):
            continue
        if (y1 - y0) < 0.25 * gap and (x1 - x0) < 0.25 * gap:
            continue  # specks, dots, stray pen marks
        parts.append([x0, x1, y0, y1, [i]])

    if not parts:
        return Reading(None, 1.0, blank=True, note="blank")

    # Join strokes that belong to one digit (e.g. a 4 or 5 drawn in two strokes).
    parts.sort()
    digits = [parts[0]]
    for p in parts[1:]:
        d = digits[-1]
        overlap = min(d[1], p[1]) - max(d[0], p[0])
        if overlap > 0.4 * min(d[1] - d[0], p[1] - p[0]):
            d[0], d[1] = min(d[0], p[0]), max(d[1], p[1])
            d[2], d[3] = min(d[2], p[2]), max(d[3], p[3])
            d[4] += p[4]
        else:
            digits.append(p)
    # A short flat piece next to a tall digit is a serif or stray dash, not a digit.
    tallest = max(d[3] - d[2] for d in digits)
    digits = [d for d in digits if d[3] - d[2] >= 0.4 * tallest]

    # Students sometimes write their name to the right; keep the leftmost digits
    # and treat anything beyond two of them as a sign something else was read.
    if len(digits) > 2:
        return Reading(None, 0.0, note=f"{len(digits)} marks found")

    value, prob = 0, 1.0
    for d in digits:
        m = np.isin(labels, d[4])
        p = _classify(m, ink)
        value = value * 10 + int(p.argmax())
        prob *= float(p.max())
    return Reading(value, prob)
