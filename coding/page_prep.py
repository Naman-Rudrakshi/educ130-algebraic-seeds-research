"""Page preparation for the automated coder (Tool 2, step 1). No API calls here.

For each student:
  * header blanking: the header strip (tracking number, group number, and any name written
    near it) is painted white on every page image before it can be sent anywhere. The strip
    ends just below the printed "Group Number:" line, found with Apple Vision OCR; if that
    line can't be found, a fixed fallback strip is used and the page is flagged.
  * grid detection on the front (scikit-image): long horizontal and vertical dark lines,
    connected components of grid-sized squares, sorted into 4 rows x 3 columns.
  * deskew: the page is rotated so the grid rows are level.
  * crops: one crop per printed grid with a margin (to keep sums written beside it),
    a thin blue frame drawn just outside the grid so the model knows which grid is meant.

Everything is saved for auditing in <data dir>/auto_runs/pages/<tracking>/:
    front.jpg, back.jpg       header-blanked, deskewed full pages (what the model sees)
    box_01.jpg .. box_12.jpg  grid crops
    prep.json                 grid boxes, angle, flags

Period 6 adds (see prepare_p6):
    mid_1.jpg ..              mid-period photos of the front: every "Tracking Number",
                              "Group Number" and "Name" label in the photo is whited out with
                              the space after it (other students' papers are often in the
                              shot), then the photo is cropped to the grids when they are found.
                              A photo with no label found is not sent, and flagged.
    hint.jpg, hint_back.jpg   the hint card (header blanked) and its back (no header)

Run on its own to prepare pages without calling the API:
    python3 coding/page_prep.py --students 8,14,24
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from skimage import filters, measure, morphology

import store

PREP_VERSION = "1"
PREP_VERSION_P6 = "4"     # hint cards: label blanking keeps the version letter
DETECT_SIDE = 1600          # long side used for detection and OCR
ROWS, COLS = 4, 3


def out_dir(tracking: str) -> Path:
    return store.DATA_DIR / "auto_runs" / "pages" / tracking


def _file_hash(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


# ---------------------------------------------------------------- header blanking

def header_bottom(img_1600: Path) -> float | None:
    """Fraction of page height just below the printed 'Tracking/Group Number' lines."""
    tool = store._ocr_binary()
    if not tool:
        return None
    r = subprocess.run([str(tool), "page", str(img_1600)], capture_output=True, text=True)
    try:
        lines = json.loads(r.stdout).get("lines", [])
    except json.JSONDecodeError:
        return None
    bottoms = [ln["box"][1] + ln["box"][3] for ln in lines
               if re.search(r"tracking|group\s*num", ln.get("text", ""), re.I)
               and ln["box"][1] < 0.4]
    return max(bottoms) if bottoms else None


LABEL_RE = re.compile(r"tracking|group\s*num|\bname\b", re.I)


def ocr_lines(img_path: Path) -> tuple[int, list[dict]] | None:
    tool = store._ocr_binary()
    if not tool:
        return None
    r = subprocess.run([str(tool), "page", str(img_path)], capture_output=True, text=True)
    try:
        res = json.loads(r.stdout)
    except json.JSONDecodeError:
        return None
    return res.get("rotation", 0), res.get("lines", [])


def blank_labels(img: Image.Image, lines: list[dict]) -> tuple[Image.Image, int]:
    """White out every tracking / group / name label with room for what was written after
    it. Returns the image and the number of labels found."""
    img = img.copy()
    draw = ImageDraw.Draw(img)
    n = 0
    for ln in lines:
        if not LABEL_RE.search(ln.get("text", "")):
            continue
        x, y, w, h = ln["box"]
        if h > 2 * w:            # text on its side: give the room below instead of right
            box = (x - 1.0 * w, y - 0.2 * h, x + 2.2 * w, y + h + max(0.12, 1.0 * h))
        else:
            # numbers are often written above the line, so leave more room upward
            box = [x - 0.2 * w, y - 2.5 * h, x + w + max(0.12, 1.0 * w), y + 2.2 * h]
            # stop just above the next printed line under the label (e.g. the hint card's
            # first tick box), so nothing that is coded gets covered
            for o in lines:
                ox, oy, ow, oh = o["box"]
                if (o is not ln and not LABEL_RE.search(o.get("text", "")) and oy > y + 0.6 * h
                        and oy < box[3] and ox < box[2] and ox + ow > box[0]):
                    box[3] = max(y + h, oy - 0.15 * oh)
        draw.rectangle([box[0] * img.width, box[1] * img.height,
                        box[2] * img.width, box[3] * img.height], fill="white")
        n += 1
    return img, n


def blank_header(img: Image.Image, frac: float) -> Image.Image:
    img = img.copy()
    ImageDraw.Draw(img).rectangle([0, 0, img.width, int(frac * img.height)], fill="white")
    return img


# ---------------------------------------------------------------- grid detection

def detect_grids(gray: np.ndarray) -> list[tuple[int, int, int, int]]:
    """(x, y, w, h) of grid-sized squares made of long ruled lines, in pixels."""
    H, W = gray.shape
    dark = gray < filters.threshold_sauvola(gray, window_size=51, k=0.15)
    L = max(15, W // 40)
    hor = morphology.binary_opening(dark, np.ones((1, L), bool))
    ver = morphology.binary_opening(dark, np.ones((L, 1), bool))
    lines = morphology.binary_dilation(hor | ver, np.ones((3, 3), bool))
    found = []
    for r in measure.regionprops(measure.label(lines)):
        y0, x0, y1, x1 = r.bbox
        w, h = x1 - x0, y1 - y0
        if 0.07 * W < w < 0.25 * W and 0.75 < w / h < 1.33 and 0.08 < r.area / (w * h) < 0.45:
            found.append((x0, y0, w, h))
    return found


def _aligned(grids: list[tuple]) -> list[tuple]:
    """Drop squares that don't fit the printed layout: wrong size, or not lined up with
    at least 2 others in a row and 3 others in a column."""
    if not grids:
        return grids
    med = float(np.median([g[2] for g in grids]))
    grids = [g for g in grids if 0.8 * med < g[2] < 1.25 * med]
    cx = lambda g: g[0] + g[2] / 2
    cy = lambda g: g[1] + g[3] / 2
    keep = []
    for g in grids:
        same_row = sum(abs(cy(o) - cy(g)) < 0.5 * med for o in grids if o is not g)
        same_col = sum(abs(cx(o) - cx(g)) < 0.5 * med for o in grids if o is not g)
        if same_row >= COLS - 1 and same_col >= ROWS - 1:
            keep.append(g)
    return keep


def arrange(grids: list[tuple]) -> list[tuple] | None:
    """Sort 12 grids into reading order (4 rows x 3 cols); None if they don't fit."""
    grids = _aligned(grids)
    if len(grids) != ROWS * COLS:
        return None
    by_y = sorted(grids, key=lambda g: g[1] + g[3] / 2)
    rows = [sorted(by_y[i * COLS:(i + 1) * COLS], key=lambda g: g[0]) for i in range(ROWS)]
    # sanity: each row's grids must overlap vertically
    for row in rows:
        tops, bots = [g[1] for g in row], [g[1] + g[3] for g in row]
        if max(tops) > min(bots):
            return None
    return [g for row in rows for g in row]


def skew_angle(grids: list[tuple]) -> float:
    """Mean slope of the grid rows, in degrees (positive = rows rise to the right)."""
    angles = []
    for i in range(ROWS):
        row = grids[i * COLS:(i + 1) * COLS]
        (xa, ya), (xb, yb) = [(g[0] + g[2] / 2, g[1] + g[3] / 2) for g in (row[0], row[-1])]
        angles.append(np.degrees(np.arctan2(ya - yb, xb - xa)))
    return float(np.median(angles))


# ---------------------------------------------------------------- per student

def _small(img: Image.Image, side: int) -> Image.Image:
    img = img.copy()
    img.thumbnail((side, side), Image.LANCZOS)
    return img


def p6_sources(s: dict) -> dict[str, str]:
    """Period 6: front (end of period), back (reflection), mid_1.. (mid-period fronts),
    hint and hint_back, each a path under period_6_raw/."""
    files = lambda k: [p["file"] for p in sorted(s["pages"], key=lambda p: p["duplicate"])
                       if p["kind"] == k]
    src = {"front": s["front_file"]}
    if s.get("back_file"):
        src["back"] = s["back_file"]
    for i, f in enumerate([f for f in files("mid_front") if f != s["front_file"]], start=1):
        src[f"mid_{i}"] = f
    for k in ("hint", "hint_back"):
        f = files(k) or files("mid_" + k)
        if f:
            src[k] = f[0]
    return src


def prepare(tracking: str, cfg: dict, force: bool = False) -> dict:
    """Prepare one student's pages; cached unless the source photos or settings change."""
    s = store.student(tracking)
    if s is None:
        raise KeyError(tracking)
    d = out_dir(tracking)
    d.mkdir(parents=True, exist_ok=True)
    settings = {"prep_version": PREP_VERSION, "page_long_side": cfg["page_long_side"],
                "crop_source_side": cfg["crop_source_side"], "crop_margin": cfg["crop_margin"],
                "header_fallback": cfg["header_fallback"]}
    sources = {}
    if store.PERIOD == "6":
        settings["period"] = "6"
        settings["prep_version"] = PREP_VERSION_P6
        sources = p6_sources(s)
    else:
        for side in ("front", "back"):
            if s.get(f"{side}_file"):
                sources[side] = s[f"{side}_file"]
    src_hash = {k: _file_hash(store.RAW_DIR / v) for k, v in sources.items()}
    if store.PERIOD == "6":     # a page turned in the app must be prepared again
        src_hash = {k: f"{h}:r{store.rotation(store.RAW_DIR / sources[k])}"
                    for k, h in src_hash.items()}
    meta_path = d / "prep.json"
    if meta_path.exists() and not force:
        meta = json.loads(meta_path.read_text())
        if meta.get("settings") == settings and meta.get("source_hash") == src_hash:
            return meta

    meta = {"tracking": tracking, "settings": settings, "source_hash": src_hash,
            "sources": sources, "flags": [], "pages": {}}
    for old in d.glob("*.jpg"):          # nothing stale from an earlier preparation
        old.unlink()
    for side, fname in sources.items():
        if side.startswith("mid_") or side == "hint_back":
            _prep_extra(side, fname, cfg, meta, d)
            continue
        small_p = store.page_image(fname, DETECT_SIDE)
        big_p = store.page_image(fname, cfg["crop_source_side"])
        if small_p is None or big_p is None:
            meta["flags"].append(f"{side}: could not read photo {fname}")
            continue
        big = Image.open(big_p).convert("RGB")

        if side == "hint":       # keep "Version A/B" (top right): blank only the label
            res = ocr_lines(small_p)
            blanked, n = blank_labels(big, res[1]) if res and res[0] == 0 else (big, 0)
            if n:
                _small(blanked, cfg["page_long_side"]).save(d / f"{side}.jpg", quality=88)
                meta["pages"][side] = {"labels_blanked": n}
                continue
            meta["flags"].append("hint: Tracking Number label not found; blanked the top "
                                 "strip instead (the version letter may be hidden)")
        cut = header_bottom(small_p)
        if cut is None:
            cut = cfg["header_fallback"][side if side in cfg["header_fallback"] else "front"]
            meta["flags"].append(f"{side}: header line not found by OCR; blanked the top "
                                 f"{cut:.0%} instead")
        else:
            cut = min(cut + 0.008, 0.35)
        raw = big                     # unblanked copy, used only for finding the grids
        big = blank_header(big, cut)
        page = {"header_cut": round(cut, 4)}

        if side == "front":
            gray = np.asarray(_small(raw, DETECT_SIDE).convert("L"), dtype=float) / 255
            grids = arrange(detect_grids(gray))
            angle = skew_angle(grids) if grids else 0.0
            if grids and abs(angle) > 0.4:
                rot = lambda im: im.rotate(-angle, resample=Image.BICUBIC, expand=False,
                                           fillcolor="white")
                big, raw = rot(big), rot(raw)
                gray = np.asarray(_small(raw, DETECT_SIDE).convert("L"), dtype=float) / 255
                grids = arrange(detect_grids(gray))
            page["deskew_degrees"] = round(angle, 2)
            if grids is None:
                meta["flags"].append("front: did not find exactly 12 grids in a 4x3 layout; "
                                     "the model reads the boxes from the full page")
                page["grids"] = None
            else:
                scale = big.width / gray.shape[1]
                page["grids"] = []
                for i, (x, y, w, h) in enumerate(grids, start=1):
                    X, Y, Wd, Ht = (int(v * scale) for v in (x, y, w, h))
                    m = int(cfg["crop_margin"] * Wd)
                    box = (max(0, X - m), max(0, Y - m),
                           min(big.width, X + Wd + m), min(big.height, Y + Ht + m))
                    crop = big.crop(box)
                    pad = max(4, Wd // 60)
                    ImageDraw.Draw(crop).rectangle(
                        [X - box[0] - pad, Y - box[1] - pad,
                         X - box[0] + Wd + pad, Y - box[1] + Ht + pad],
                        outline=(40, 110, 230), width=max(2, Wd // 150))
                    crop.save(d / f"box_{i:02d}.jpg", quality=90)
                    page["grids"].append({"box_id": i, "grid": [X, Y, Wd, Ht],
                                          "crop": list(box)})
        _small(big, cfg["page_long_side"]).save(d / f"{side}.jpg", quality=88)
        meta["pages"][side] = page
    meta_path.write_text(json.dumps(meta, indent=1))
    return meta


def _prep_extra(side: str, fname: str, cfg: dict, meta: dict, d: Path) -> None:
    """Period 6 mid-period photos and hint-card backs."""
    small_p = store.page_image(fname, DETECT_SIDE)
    big_p = store.page_image(fname, cfg["crop_source_side"])
    if small_p is None or big_p is None:
        meta["flags"].append(f"{side}: could not read photo {fname}")
        return
    big = Image.open(big_p).convert("RGB")
    page: dict = {}
    if side == "hint_back":      # scrap work; the header is on the other side of the card
        _small(big, cfg["page_long_side"]).save(d / f"{side}.jpg", quality=88)
        meta["pages"][side] = page
        return
    res = ocr_lines(small_p)
    if res is None or res[0] != 0:
        meta["flags"].append(f"{side}: could not read the text to find the header; "
                             f"photo not sent")
        return
    big, n = blank_labels(big, res[1])
    page["labels_blanked"] = n
    if n == 0:
        meta["flags"].append(f"{side}: no Tracking/Group Number label found (covered?); "
                             f"photo not sent")
        return
    gray = np.asarray(Image.open(small_p).convert("L"), dtype=float) / 255
    grids = arrange(detect_grids(gray))
    if grids:                    # all 12 found: crop to them plus room for work around them
        sc = big.width / gray.shape[1]
        med = float(np.median([g[2] for g in grids])) * sc
        x0 = min(g[0] for g in grids) * sc - 0.7 * med
        y0 = min(g[1] for g in grids) * sc - 0.6 * med
        x1 = max(g[0] + g[2] for g in grids) * sc + 0.7 * med
        y1 = max(g[1] + g[3] for g in grids) * sc + 1.2 * med
        box = tuple(int(v) for v in (max(0, x0), max(0, y0), min(big.width, x1),
                                     min(big.height, y1)))
        big = big.crop(box)
        page["crop"] = list(box)
    _small(big, cfg["page_long_side"]).save(d / f"{side}.jpg", quality=88)
    meta["pages"][side] = page


def main(argv=None):
    import auto_coder
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--students", help="comma-separated tracking numbers (default: all)")
    ap.add_argument("--force", action="store_true", help="redo even if cached")
    ap.add_argument("--period", default="5", help="class period: 5 (default) or 6")
    a = ap.parse_args(argv)
    store.use_period(a.period)
    cfg = auto_coder.load_config()
    ids = a.students.split(",") if a.students else [s["tracking"] for s in store.students()]
    for t in ids:
        m = prepare(t, cfg, a.force)
        n = len(m["pages"].get("front", {}).get("grids") or [])
        extra = ", ".join(k for k in m["pages"] if k not in ("front", "back"))
        print(f"{t:>10}: {n} grids, deskew {m['pages'].get('front', {}).get('deskew_degrees')}°"
              + (f", also {extra}" if extra else "")
              + (f"  FLAGS: {'; '.join(m['flags'])}" if m["flags"] else ""))
    print(f"\nSaved under {store.DATA_DIR / 'auto_runs' / 'pages'}")


if __name__ == "__main__":
    sys.exit(main())
