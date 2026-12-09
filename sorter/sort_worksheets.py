#!/usr/bin/env python3
"""Sort photographed student worksheets into Group_<g>/Student_<t>/ folders.

The front of each worksheet has a handwritten tracking number and group number
in the top-left corner. The back usually doesn't, but photos are taken in order,
so a front is followed by its back. Handwriting is read with Apple's Vision OCR
(macOS only, no installs needed); each number is read several ways and voted on.
Anything without a clear answer is copied to _needs_review/ instead.

    python3 sort_worksheets.py period_5_raw                 # -> period_5_raw_sorted/
    python3 sort_worksheets.py period_5_raw -o out --force  # overwrite out/

After a run, fill in the tracking/group columns of _needs_review/review.csv
and rerun with --overrides <that csv> to place those pages too. Originals are
never moved or changed; everything is copied.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import digits  # noqa: E402  (local module: handwritten-digit model)

IMAGE_EXTS = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".tif", ".tiff"}

FRONT_WORDS = ("magic square", "calteach", "twelve squares")
BACK_WORDS = ("flowchart", "challenging", "approach the problem")

# Plausible ranges; a reading outside them is treated as a misread.
MAX_TRACKING = 99
MAX_GROUP = 20

# Letters Vision commonly returns for handwritten digits.
LOOKALIKES = str.maketrans({
    "O": "0", "o": "0", "D": "0", "Q": "0",
    "l": "1", "I": "1", "i": "1", "|": "1", "!": "1", "/": "1", "]": "1", "[": "1", "L": "1",
    "Z": "2", "z": "2",
    "S": "5", "s": "5",
    "b": "6", "G": "6",
    "T": "7",
    "B": "8",
    "g": "9", "q": "9",
    "A": "4", "y": "4", "H": "4", "h": "4",
})


# ---------------------------------------------------------------- OCR helper

def ocr_binary() -> Path:
    """Compile ocr.swift on first use (or when it changes)."""
    src = HERE / "ocr.swift"
    out = HERE / ".build" / "ocr"
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        out.parent.mkdir(exist_ok=True)
        print("Compiling OCR helper (one time)...", file=sys.stderr)
        r = subprocess.run(["swiftc", "-O", str(src), "-o", str(out)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit(f"Could not compile {src}:\n{r.stderr}")
    return out


def run_ocr(*args: str) -> dict:
    r = subprocess.run([str(ocr_binary()), *args], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return {"error": r.stderr.strip() or r.stdout.strip() or "ocr failed"}
    return json.loads(r.stdout)


# ---------------------------------------------------------------- reading a page

@dataclass
class Field:
    """What was read in one answer blank (tracking or group)."""
    value: int | None = None
    confident: bool = False
    blank: bool = False
    cnn: int | None = None          # digit model's reading
    cnn_prob: float = 0.0
    votes: dict = field(default_factory=dict)  # Vision OCR readings -> weight

    @property
    def vision(self) -> int | None:
        return max(self.votes, key=self.votes.get) if self.votes else None

    def describe(self) -> str:
        cnn = "blank" if self.blank else f"{self.cnn} ({self.cnn_prob:.0%})"
        vis = ", ".join(f"{v}:{w:.1f}" for v, w in
                        sorted(self.votes.items(), key=lambda kv: -kv[1])) or "-"
        return f"digit model {cnn}; vision {vis}"


@dataclass
class Page:
    path: Path
    kind: str = "unknown"          # front | back | unknown
    tracking: Field = field(default_factory=Field)
    group: Field = field(default_factory=Field)
    error: str = ""
    rotation: int = 0
    header: tuple | None = None     # normalized rect around both answer blanks

    @property
    def confident(self) -> bool:
        return self.tracking.confident and self.group.confident

    @property
    def key(self) -> tuple[int, int] | None:
        return (self.group.value, self.tracking.value) if self.confident else None


def to_number(text: str) -> int | None:
    """'1 7' -> 17, 'Z' -> 2, 'Seth' -> None."""
    t = text.strip().strip("_-.,:;'\"`~")
    if not t or len(t) > 4:
        return None
    t = t.translate(LOOKALIKES).replace(" ", "")
    return int(t) if t.isdigit() else None


def find_label(lines: list[dict], word: str) -> dict | None:
    hits = [l for l in lines if word in l["text"].lower()]
    return min(hits, key=lambda l: l["box"][1]) if hits else None


def label_crops(label: dict) -> list[tuple[float, float, float, float]]:
    """Regions just right of a printed label where the number is handwritten."""
    x, y, w, h = label["box"]
    right = x + w
    # The label ends with "Number:"; the line for the answer starts right after.
    tight = (right - 0.1 * w, y - 0.7 * h, 0.75 * w, 2.3 * h)
    wide = (right - 0.1 * w, y - 1.0 * h, 1.3 * w, 2.8 * h)
    return [tight, wide]


# Where the digit model's crop sits relative to the label, in label heights.
DIGIT_CROP_ABOVE, DIGIT_CROP_TALL = 2.2, 4.2


def digit_crop(label: dict) -> tuple[float, float, float, float]:
    x, y, w, h = label["box"]
    return (x + w + 0.003, y - DIGIT_CROP_ABOVE * h, 0.75 * w, DIGIT_CROP_TALL * h)


def vision_votes(page_lines: list[dict], label: dict, crops: list[dict], maximum: int) -> dict:
    """Numbers Vision OCR sees in the blank, weighted by how often and how surely."""
    votes: dict[int, float] = defaultdict(float)

    # Full-page OCR: a number on the label's row, just to its right.
    lx, ly, lw, lh = label["box"]
    for l in page_lines:
        x, y, w, h = l["box"]
        cy, lcy = y + h / 2, ly + lh / 2
        if lx + lw - 0.01 < x < lx + lw + 0.6 * lw and abs(cy - lcy) < 0.9 * lh:
            n = to_number(l["text"])
            if n is not None and 0 < n <= maximum:
                votes[n] += 2 * l["conf"]  # counts double: an independent read

    # Crops: each image variant is a vote, weighted by Vision's confidence.
    for crop in crops:
        for variant in crop["variants"]:
            seen = set()
            for l in variant["lines"]:
                for cand in [l["text"]] + [a["text"] for a in l.get("alts", [])][:1]:
                    n = to_number(cand)
                    if n is not None and 0 < n <= maximum and n not in seen:
                        seen.add(n)
                        votes[n] += l["conf"] if cand == l["text"] else 0.3 * l["conf"]
    return dict(votes)


def decide(reading: digits.Reading, votes: dict, maximum: int) -> Field:
    """Combine the digit model and Vision OCR into one answer and a yes/no on trusting it.

    Vision alone is too unreliable on lone handwritten digits to be trusted, but
    it's an independent second opinion: agreement lowers the bar, a strong
    contrary reading vetoes.
    """
    f = Field(blank=reading.blank, cnn=reading.value, cnn_prob=reading.prob, votes=votes)
    f.value = reading.value
    if reading.blank or reading.value is None or not (0 < reading.value <= maximum):
        return f
    vis = f.vision
    vis_strong = vis is not None and votes[vis] >= 2.5
    if vis == reading.value and (reading.prob >= 0.6 or vis_strong):
        f.confident = True
    elif reading.prob >= 0.85 and not (vis_strong and vis != reading.value):
        f.confident = True
    return f


def read_page(path: Path) -> Page:
    page = Page(path)
    res = run_ocr("page", str(path))
    if "error" in res:
        page.error = res["error"]
        return page
    lines = res["lines"]
    text = "\n".join(l["text"].lower() for l in lines)
    is_front = any(w in text for w in FRONT_WORDS)
    is_back = any(w in text for w in BACK_WORDS)
    page.kind = "front" if is_front and not is_back else "back" if is_back and not is_front else "unknown"

    labels = {"tracking": find_label(lines, "tracking"), "group": find_label(lines, "group n")}
    if not all(labels.values()):
        page.error = "could not find the Tracking/Group labels"
        return page

    tx, ty, tw, th = labels["tracking"]["box"]
    gx, gy, gw, gh = labels["group"]["box"]
    page.rotation = res["rotation"]
    page.header = (min(tx, gx) - 0.01, ty - 2.2 * th, 2.4 * max(tw, gw), gy + gh - ty + 3.4 * th)

    rects = label_crops(labels["tracking"]) + label_crops(labels["group"])
    crops = run_ocr("crop", str(path), str(res["rotation"]), *(str(v) for r in rects for v in r))
    if "error" in crops:
        page.error = crops["error"]
        return page

    with tempfile.TemporaryDirectory() as tmp:
        for i, (name, maximum) in enumerate((("tracking", MAX_TRACKING), ("group", MAX_GROUP))):
            png = Path(tmp) / f"{name}.png"
            saved = run_ocr("save", str(path), str(res["rotation"]), str(png),
                            *(str(v) for v in digit_crop(labels[name])))
            if "error" in saved:
                page.error = saved["error"]
                return page
            top = DIGIT_CROP_ABOVE / DIGIT_CROP_TALL
            reading = digits.read_number(png, top, top + 1 / DIGIT_CROP_TALL)
            votes = vision_votes(lines, labels[name], crops["crops"][2 * i:2 * i + 2], maximum)
            setattr(page, name, decide(reading, votes, maximum))
    return page


# ---------------------------------------------------------------- pairing

@dataclass
class Sheet:
    """One student's worksheet: a front and (usually) its back."""
    front: Page | None
    back: Page | None
    key: tuple[int, int] | None = None   # (group, tracking)
    problems: list[str] = field(default_factory=list)
    manual: bool = False                 # numbers came from the overrides CSV

    @property
    def guess(self) -> tuple[int, int] | None:
        """Best (unconfirmed) reading, for spotting collisions."""
        for p in self.pages:
            if p.tracking.value and p.group.value:
                return (p.group.value, p.tracking.value)
        return None

    @property
    def pages(self) -> list[Page]:
        return [p for p in (self.front, self.back) if p]


def img_number(p: Path) -> tuple:
    m = re.search(r"(\d+)", p.stem)
    return (int(m.group(1)) if m else 1 << 30, p.name)


def pair_pages(pages: list[Page]) -> list[Sheet]:
    sheets: list[Sheet] = []
    i = 0
    while i < len(pages):
        p = pages[i]
        nxt = pages[i + 1] if i + 1 < len(pages) else None
        if p.kind == "front":
            if nxt and nxt.kind == "back":
                sheets.append(Sheet(p, nxt))
                i += 2
                continue
            s = Sheet(p, None)
            s.problems.append("no back page follows this front")
            sheets.append(s)
        elif p.kind == "back":
            s = Sheet(None, p)
            s.problems.append("back page with no front before it")
            sheets.append(s)
        else:
            s = Sheet(None, None)
            s.front = p  # keep it somewhere so it is reported
            s.problems.append("can't tell if this is a front or a back" +
                              (f" ({p.error})" if p.error else ""))
            sheets.append(s)
        i += 1

    for s in sheets:
        if s.problems:
            continue
        f, b = s.front, s.back
        if f.key:
            s.key = f.key
            # Some students also wrote their numbers on the back; they must agree.
            if b.key and b.key != f.key:
                s.problems.append(f"front reads group {f.key[0]} / #{f.key[1]} but back "
                                  f"reads group {b.key[0]} / #{b.key[1]}")
                s.key = None
        elif b.key:
            s.key = b.key  # front unreadable but back was filled in clearly
        else:
            unsure = [f"{n} {'is blank' if fl.blank else f'unsure ({fl.describe()})'}"
                      for n, fl in (("tracking", f.tracking), ("group", f.group))
                      if not fl.confident]
            s.problems.append("; ".join(unsure))

    flag_duplicates(sheets)
    return sheets


def flag_duplicates(sheets: list[Sheet]) -> None:
    """Two sheets claiming one student means one was misread: send both to review.

    Also checks unsure best guesses: a confident 14 colliding with an unsure 14
    elsewhere is suspect too. Numbers typed into the overrides CSV are trusted;
    anything colliding with them goes to review instead.
    """
    claims = defaultdict(list)
    for s in sheets:
        k = s.key if s.key and not s.problems else s.guess
        if k:
            claims[k].append(s)
    for key, dupes in claims.items():
        placed = [d for d in dupes if d.key and not d.problems]
        if len(dupes) < 2 or not placed:
            continue
        manual = [d for d in placed if d.manual]
        names = ", ".join(d.pages[0].path.name for d in dupes)
        for d in dupes:
            if d.manual or (d not in placed and not manual):
                if d not in placed:
                    d.problems.append(f"group {key[0]} / #{key[1]} also read on {names}")
                continue
            d.problems.append(f"group {key[0]} / #{key[1]} also read on {names}")
            d.key = None


# ---------------------------------------------------------------- overrides

def load_overrides(path: Path) -> dict[str, tuple[int, int]]:
    out = {}
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            t, g = row.get("tracking", "").strip(), row.get("group", "").strip()
            if t.isdigit() and g.isdigit():
                out[row["file"]] = (int(g), int(t))
    return out


def apply_overrides(sheets: list[Sheet], overrides: dict[str, tuple[int, int]]) -> None:
    for s in sheets:
        keys = {overrides[p.path.name] for p in s.pages if p.path.name in overrides}
        if len(keys) == 1:
            s.key = keys.pop()
            s.problems = []
            s.manual = True
        elif len(keys) > 1:
            s.problems = ["overrides CSV gives different numbers for front and back"]
            s.key = None


# ---------------------------------------------------------------- output

def write_output(sheets: list[Sheet], out: Path) -> tuple[int, int]:
    review = out / "_needs_review"
    rows, placed, flagged = [], 0, 0
    for s in sheets:
        for p, side in ((s.front, "front"), (s.back, "back")):
            if not p:
                continue
            if s.key and not s.problems:
                g, t = s.key
                dest = out / f"Group_{g:02d}" / f"Student_{t:02d}"
                dest.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p.path, dest / f"{side}_{p.path.name}")
                placed += 1
            else:
                review.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p.path, review / p.path.name)
                flagged += 1
                partner = s.back if p is s.front else s.front
                rows.append({
                    "file": p.path.name,
                    "page": p.kind,
                    "paired_with": partner.path.name if partner else "",
                    "guess_tracking": p.tracking.value or "",
                    "guess_group": p.group.value or "",
                    "reason": "; ".join(s.problems),
                    "tracking": "",
                    "group": "",
                })
    if rows:
        with open(review / "review.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return placed, flagged


def write_review_sheet(sheets: list[Sheet], review: Path, per_image: int = 10) -> None:
    """Save snapshots of each review sheet's number blanks, so review.csv can be
    filled in without opening every photo."""
    from PIL import Image, ImageDraw, ImageFont

    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for s in sheets:
            if s.key and not s.problems:
                continue
            p = s.front or s.back
            caption = " + ".join(x.path.name for x in s.pages)
            guess = f"guess: #{p.tracking.value or '?'} / group {p.group.value or '?'}"
            snap = None
            if p.header:
                png = Path(tmp) / f"{len(rows)}.png"
                if "error" not in run_ocr("save", str(p.path), str(p.rotation), str(png),
                                          *(str(v) for v in p.header)):
                    snap = Image.open(png).convert("RGB")
                    snap = snap.resize((round(snap.width * 160 / snap.height), 160))
            rows.append((caption, guess, "; ".join(s.problems), snap))

    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 18)
    except OSError:
        font = ImageFont.load_default()
    for n in range(0, len(rows), per_image):
        chunk = rows[n:n + per_image]
        W, H = 1400, 190 * len(chunk)
        img = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(img)
        for i, (caption, guess, reason, snap) in enumerate(chunk):
            y = i * 190
            if snap:
                img.paste(snap.crop((0, 0, min(snap.width, 620), 160)), (10, y + 15))
            d.text((650, y + 20), caption, fill="black", font=font)
            d.text((650, y + 50), guess, fill="#444", font=font)
            for j, line in enumerate(_wrap(reason, 70)[:4]):
                d.text((650, y + 85 + 22 * j), line, fill="#a33", font=font)
            d.line((0, y + 189, W, y + 189), fill="#ccc")
        img.save(review / f"review_sheet_{n // per_image + 1}.png")


def _wrap(text: str, width: int) -> list[str]:
    out, line = [], ""
    for word in text.split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return out + [line] if line else out


def write_report(pages: list[Page], sheets: list[Sheet], out: Path) -> None:
    sheet_of = {p.path.name: s for s in sheets for p in s.pages}
    with open(out / "ocr_report.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "page", "tracking", "tracking_sure", "tracking_detail",
                    "group", "group_sure", "group_detail", "placed_as", "problems",
                    "paired_with", "rotation", "header"])
        for p in pages:
            s = sheet_of.get(p.path.name)
            partner = next((x for x in s.pages if x is not p), None) if s else None
            placed = f"Group_{s.key[0]:02d}/Student_{s.key[1]:02d}" if s and s.key and not s.problems else "_needs_review"
            w.writerow([p.path.name, p.kind,
                        p.tracking.value or "", p.tracking.confident, p.tracking.describe(),
                        p.group.value or "", p.group.confident, p.group.describe(),
                        placed, "; ".join(s.problems) if s else p.error,
                        partner.path.name if partner else "", p.rotation,
                        " ".join(f"{v:.4f}" for v in p.header) if p.header else ""])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path, help="folder of raw worksheet photos")
    ap.add_argument("-o", "--output", type=Path, help="output folder (default: <input>_sorted)")
    ap.add_argument("--overrides", type=Path, help="filled-in review.csv from a previous run")
    ap.add_argument("--force", action="store_true", help="replace the output folder if it exists")
    ap.add_argument("-j", "--jobs", type=int, default=4, help="pages to OCR at once")
    a = ap.parse_args()

    if sys.platform != "darwin":
        sys.exit("This script uses Apple's Vision OCR and needs macOS.")
    src = a.input.resolve()
    out = (a.output or src.with_name(src.name + "_sorted")).resolve()
    if out == src or src in out.parents:
        sys.exit("Output folder must be outside the input folder.")
    # Read overrides first: the CSV usually lives in the output folder --force replaces.
    overrides = load_overrides(a.overrides) if a.overrides else {}
    if out.exists():
        if not a.force:
            sys.exit(f"{out} already exists. Use --force to replace it, or -o for another folder.")
        shutil.rmtree(out)

    files = sorted((p for p in src.iterdir() if p.suffix.lower() in IMAGE_EXTS), key=img_number)
    if not files:
        sys.exit(f"No images found in {src}")
    ocr_binary()
    print(f"Reading {len(files)} pages...", file=sys.stderr)
    with ThreadPoolExecutor(a.jobs) as ex:
        pages = []
        for i, p in enumerate(ex.map(read_page, files), 1):
            pages.append(p)
            mark = "ok " if p.confident else "?? " if p.kind == "front" else "   "
            print(f"  [{i:>3}/{len(files)}] {mark}{p.path.name:<20} {p.kind:<7} "
                  f"tracking={p.tracking.value} group={p.group.value}", file=sys.stderr)

    sheets = pair_pages(pages)
    if overrides:
        apply_overrides(sheets, overrides)
        flag_duplicates(sheets)
    out.mkdir(parents=True)
    placed, flagged = write_output(sheets, out)
    write_report(pages, sheets, out)
    if overrides:
        # The CSV often lived in the output folder that --force just replaced.
        with open(out / "manual_overrides.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["file", "tracking", "group"])
            for name, (g, t) in sorted(overrides.items()):
                w.writerow([name, t, g])
    if flagged:
        write_review_sheet(sheets, out / "_needs_review")

    students = {s.key for s in sheets if s.key and not s.problems}
    groups = {k[0] for k in students}
    print(f"\nSorted {placed} pages into {len(students)} students across {len(groups)} groups.")
    if flagged:
        print(f"{flagged} pages need a look: {out / '_needs_review'}")
        print(f"  Check them with:  python3 {Path(__file__).parent / 'review.py'} {a.input}")
    print(f"Per-page details: {out / 'ocr_report.csv'}")


if __name__ == "__main__":
    main()
