"""Students, saved coding records, page images and CSV export, shared by both tools.

A coding record is one JSON file per student per coder:
    coding_data/<coder>/<tracking>.json          (period 5)
    coding_data_p6/<coder>/<tracking>.json       (period 6)
Every save is also appended to <data dir>/<coder>/_history.jsonl, so nothing is
ever lost, even if a record is overwritten by mistake.

The class period is chosen with use_period("6") (the tools' --period option) or the
CODING_PERIOD environment variable; the default is period 5.
"""
from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

import codebook
import measures as M

HERE = Path(__file__).resolve().parent
CONFIG = json.loads((HERE / "config.json").read_text())
N_PRINTED_BOXES = 12
_lock = threading.Lock()
PERIOD = RAW_DIR = DATA_DIR = STUDENTS_CSV = PAGES_CSV = None


def use_period(period: str) -> None:
    """Point every path at one class period's photos, mapping and coding data."""
    global PERIOD, RAW_DIR, DATA_DIR, STUDENTS_CSV, PAGES_CSV
    period = str(period)
    if period not in CONFIG["periods"]:
        raise ValueError(f"unknown period {period!r}; config.json has "
                         f"{', '.join(CONFIG['periods'])}")
    c = CONFIG["periods"][period]
    PERIOD = period
    RAW_DIR = (HERE / c["raw_dir"]).resolve()
    DATA_DIR = Path(os.environ.get("CODING_DATA_DIR") or (HERE / c["data_dir"])).resolve()
    STUDENTS_CSV = (HERE / c["students_csv"]).resolve() if c.get("students_csv") else None
    PAGES_CSV = (HERE / c["pages_csv"]).resolve() if c.get("pages_csv") else None


use_period(os.environ.get("CODING_PERIOD") or "5")


# ---------------------------------------------------------------- students

# Period 6 photo kinds: label, then the passes that show it with its position there.
P6_KINDS = {
    "end_front": ("End of period front", {"worksheet": 0, "hint": 2}),
    "mid_front": ("Mid-period front", {"worksheet": 1}),
    "hint": ("Hint card", {"worksheet": 2, "hint": 0}),
    "hint_back": ("Hint card back", {"worksheet": 3, "hint": 1}),
    "reflection": ("Back (reflection)", {"worksheet": 4, "hint": 3}),
    "mid_reflection": ("Mid-period back", {"worksheet": 5}),
    "mid_hint": ("Hint card (mid-period photo)", {"worksheet": 6, "hint": 4}),
    "mid_hint_back": ("Hint card back (mid-period photo)", {"worksheet": 7, "hint": 5}),
}
P6_FOLDERS = {"mid_period": "first_checkpoint", "end_of_period": "end_of_per"}
SURE = ("high", "checked")


def students() -> list[dict]:
    """The file mapping, in photo order: tracking, group, front_file, back_file, ...
    plus pages_by_pass: {pass: [{label, file}]}, the photos each pass shows."""
    if PERIOD == "6":
        return _students_p6()
    with open(STUDENTS_CSV, newline="") as fh:
        out = list(csv.DictReader(fh))
    for s in out:
        s["pages_by_pass"] = {
            "worksheet": [{"label": "Front (worksheet)", "file": s["front_file"]}],
            "warmup": [{"label": "Front (worksheet)", "file": s["front_file"]}]
            + ([{"label": "Back (warm-up area)", "file": s["back_file"]}]
               if s.get("back_file") else [])}
    return out


def _students_p6() -> list[dict]:
    """One entry per tracking number in sorter/period6_pages.csv (one row per photo).
    front_file is the end-of-period front (the mid-period one if there is no end photo);
    files are paths under period_6_raw/."""
    with open(PAGES_CSV, newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["tracking"].strip()]
    by: dict[str, dict] = {}
    for i, r in enumerate(rows):
        t = r["tracking"].strip()
        s = by.setdefault(t, {"tracking": t, "group": "", "pages": [], "unsure": [],
                              "first": (r["set"] != "end_of_period", i)})
        s["group"] = s["group"] or r["group"].strip()
        kind = r["page"] if r["page"] != "front" else "front"
        kind = ("end_" if r["set"] == "end_of_period" else "mid_") + "front" if kind == "front" \
            else kind if r["set"] == "end_of_period" else "mid_" + kind
        s["pages"].append({"kind": kind, "file": f"{P6_FOLDERS[r['set']]}/{r['file']}",
                           "duplicate": r["note"].lower().startswith("duplicate")})
        if r["confidence"] not in SURE:
            s["unsure"].append(f"{r['file']} ({r['page']}): {r['note'] or r['confidence']}")
            s["check"] = s.get("check") or r["page"] != "reflection"   # fronts and hints
    out = []
    for s in sorted(by.values(), key=lambda s: s["first"]):
        pick = lambda k: [p["file"] for p in sorted(s["pages"], key=lambda p: p["duplicate"])
                          if p["kind"] == k]
        fronts = pick("end_front") or pick("mid_front")
        pbp: dict[str, list] = {}
        count: dict[str, int] = {}
        for p in s["pages"]:
            count[p["kind"]] = count.get(p["kind"], 0) + 1
        seen: dict[str, int] = {}
        for p in sorted(s["pages"], key=lambda p: p["duplicate"]):
            label, where = P6_KINDS[p["kind"]]
            seen[p["kind"]] = seen.get(p["kind"], 0) + 1
            if count[p["kind"]] > 1:
                label += f" ({seen[p['kind']]})"
            for ps, pos in where.items():
                pbp.setdefault(ps, []).append((pos, seen[p["kind"]], {"label": label,
                                                                     "file": p["file"]}))
        notes = [] if pick("end_front") else ["no end-of-period photo: boxes come from the "
                                              "mid-period photo"]
        out.append({"tracking": s["tracking"], "group": s["group"],
                    "front_file": fronts[0] if fronts else "",
                    "back_file": (pick("reflection") or [""])[0],
                    "id_status": "needs_check" if s.get("check") else "",
                    "note": "; ".join(notes + s["unsure"]),
                    "has_mid": bool(pick("mid_front")), "has_hint": bool(pick("hint") or
                                                                         pick("mid_hint")),
                    "pages": s["pages"],
                    "pages_by_pass": {ps: [x for _, _, x in sorted(v, key=lambda v: v[:2])]
                                      for ps, v in pbp.items()}})
    return out


def student(tracking: str) -> dict | None:
    return next((s for s in students() if s["tracking"] == tracking), None)


# ---------------------------------------------------------------- records

def _dir(coder: str) -> Path:
    if coder not in ("human", "auto"):
        raise ValueError(f"unknown coder {coder!r}")
    d = DATA_DIR / coder
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(coder: str, tracking: str) -> Path:
    safe = "".join(ch for ch in tracking if ch.isalnum() or ch in "-_")
    if not safe or safe != tracking:
        raise ValueError(f"bad tracking id {tracking!r}")
    return _dir(coder) / f"{safe}.json"


def blank_box(i: int) -> dict:
    b = {"box_id": i, "cells": "_,_,_/_,_,_/_,_,_", "box_order": None,
         "order_source": "default", "checked_sums": 0, "notes": ""}
    if PERIOD == "6":
        b["filled_at_mid"] = ""
    return b


def blank_record(s: dict) -> dict:
    return {
        "tracking": s["tracking"],
        "boxes": [blank_box(i) for i in range(1, N_PRINTED_BOXES + 1)],
        "codes": {},
        "status": {p: "not_started" for p in codebook.PERIOD_PASSES[PERIOD]},
        "updated": None,
    }


def load(coder: str, tracking: str) -> dict:
    s = student(tracking)
    if s is None:
        raise KeyError(tracking)
    p = _path(coder, tracking)
    rec = json.loads(p.read_text()) if p.exists() else blank_record(s)
    rec["group"] = s["group"]   # the mapping file is the source for group numbers
    for ps in codebook.PERIOD_PASSES[PERIOD]:
        rec["status"].setdefault(ps, "not_started")
    return rec


def save(coder: str, rec: dict) -> dict:
    rec = dict(rec)
    rec["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rec.pop("group", None)
    p = _path(coder, rec["tracking"])
    data = json.dumps(rec, indent=1)
    with _lock:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(data)
        os.replace(tmp, p)
        with open(_dir(coder) / "_history.jsonl", "a") as fh:
            fh.write(json.dumps(rec) + "\n")
    return rec


def all_records(coder: str) -> dict[str, dict]:
    out = {}
    for s in students():
        if _path(coder, s["tracking"]).exists():
            out[s["tracking"]] = load(coder, s["tracking"])
    return out


# ---------------------------------------------------------------- measures

def to_boxes(rec: dict) -> tuple[list[M.Box], list[str]]:
    """Record -> Box objects, plus messages for any cells that don't parse."""
    boxes, problems = [], []
    for b in rec["boxes"]:
        try:
            cells = M.parse_cells(b["cells"])
        except ValueError as e:
            problems.append(f"box {b['box_id']}: {e}")
            cells = [None] * 9
            b = {**b, "notes": f"UNREADABLE CELLS {b['cells']!r}. {b.get('notes') or ''}".strip()}
        order = b.get("box_order")
        boxes.append(M.Box(box_id=int(b["box_id"]), cells=cells,
                           box_order=int(order) if order not in (None, "") else None,
                           order_source=b.get("order_source") or "default",
                           checked_sums=int(b.get("checked_sums") or 0),
                           notes=b.get("notes") or ""))
    return boxes, problems


def compute(coder: str, rec: dict | None = None) -> dict[str, dict]:
    """Measures for every saved student (with `rec` as the latest version of its
    student). Returns tracking -> {measures, boxes, problems}."""
    recs = all_records(coder)
    if rec is not None:
        recs[rec["tracking"]] = {**rec, "group": student(rec["tracking"])["group"]}
    parsed = {t: to_boxes(r) for t, r in recs.items()}
    ms = M.all_measures({t: boxes for t, (boxes, _) in parsed.items()})
    out = {}
    for t, (boxes, problems) in parsed.items():
        out[t] = {"measures": ms[t],
                  "boxes": [{"box_id": b.box_id, "box_order": b.box_order,
                             "order_source": b.order_source, "flag_invalid": b.flag_invalid,
                             "flag_copy": b.flag_copy, "filled": b.filled} for b in boxes],
                  "problems": problems + M.order_problems(boxes),
                  "seed_boxes": M.seed_boxes(boxes),
                  "derived": derived(recs[t], boxes)}
    return out


PHASE = {"1": "ALONE", "0": "GROUP", "?": "?"}


def seed_phases(rec: dict, boxes: list) -> dict:
    """Period 6: was each seed's first box already filled in the mid-period photo, taken when
    students moved into groups? Uses the box codes (seed = box_order) and filled_at_mid."""
    mid = {b["box_id"]: b.get("filled_at_mid") or "" for b in rec["boxes"]}
    by_order = {b.box_order: b.box_id for b in boxes if b.box_order is not None}
    out = {}
    for s in ("seed_15", "seed_center5", "seed_pairs"):
        v = rec.get("codes", {}).get(s) or ""
        bid = by_order.get(int(v)) if v.isdigit() else None
        out[f"{s}_phase"] = PHASE.get(mid.get(bid, ""), "") if bid else ""
    return out


def derived(rec: dict, boxes: list | None = None) -> dict:
    """The codes in codebook.DERIVED_BY_PERIOD for this period."""
    seeds = codebook.derive_seeds(rec.get("codes", {}))
    if PERIOD != "6":
        return {**seeds, **codebook.derive(rec.get("codes", {}))}
    s = student(rec["tracking"]) or {}
    mid = [b.get("filled_at_mid") or "" for b in rec["boxes"]]
    if boxes is None:
        boxes, _ = to_boxes(rec)
        M.annotate(boxes)
    phases = seed_phases(rec, boxes) if s.get("has_mid") else {
        f"{k}_phase": "" for k in ("seed_15", "seed_center5", "seed_pairs")}
    return {**seeds, "hint_card": 1 if s.get("has_hint") else 0,
            "n_boxes_mid": sum(v == "1" for v in mid) if s.get("has_mid") else None,
            **phases}


# ---------------------------------------------------------------- export

def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".") if v != int(v) else str(int(v))
    return str(v)


def export(coder: str, out_dir: Path | None = None) -> tuple[Path, Path]:
    """Write boxes_<coder>.csv and students_<coder>.csv (section 4 schema)."""
    out_dir = out_dir or DATA_DIR / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    recs = all_records(coder)
    computed = compute(coder)
    box_path, stu_path = out_dir / f"boxes_{coder}.csv", out_dir / f"students_{coder}.csv"

    with open(box_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=codebook.box_columns(PERIOD))
        w.writeheader()
        for t, rec in recs.items():
            boxes, _ = to_boxes(rec)
            M.annotate(boxes)
            mid = {int(b["box_id"]): b.get("filled_at_mid") or "" for b in rec["boxes"]}
            for b in sorted(boxes, key=lambda b: b.box_id):
                row = {"tracking": t, "group": rec["group"], "box_id": b.box_id,
                       "box_order": _fmt(b.box_order), "order_source": b.order_source,
                       "cells": M.format_cells(b.cells), "checked_sums": b.checked_sums,
                       "flag_invalid": b.flag_invalid, "flag_copy": b.flag_copy,
                       "notes": b.notes, "coder": coder}
                if PERIOD == "6":
                    row["filled_at_mid"] = mid.get(b.box_id, "")
                w.writerow(row)

    with open(stu_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=codebook.student_columns(PERIOD))
        w.writeheader()
        for t, rec in recs.items():
            row = {"tracking": t, "group": rec["group"], "coder": coder,
                   "codebook_version": rec.get("codebook_version", codebook.CODEBOOK_VERSION),
                   "timestamp": rec.get("updated") or "",
                   "model": rec.get("model", ""), "prompt_hash": rec.get("prompt_hash", "")}
            codes = codebook.normalize(rec["codes"])
            for f in codebook.fields(PERIOD):
                row[f["name"]] = codes.get(f["name"], "")
                if f.get("evidence"):
                    row[f["evidence"]] = codes.get(f["evidence"], "")
            row.update({k: _fmt(v) for k, v in computed[t]["derived"].items()})
            row.update({k: _fmt(v) for k, v in computed[t]["measures"].items()})
            w.writerow(row)
    return box_path, stu_path


# ---------------------------------------------------------------- images

def _ocr_binary() -> Path | None:
    """The sorter's Swift helper, which writes upright JPEGs (compiled on first use)."""
    src = HERE.parent / "sorter" / "ocr.swift"
    out = HERE.parent / "sorter" / ".build" / "ocr"
    if src.exists() and (not out.exists() or out.stat().st_mtime < src.stat().st_mtime):
        out.parent.mkdir(exist_ok=True)
        subprocess.run(["swiftc", "-O", str(src), "-o", str(out)], capture_output=True)
    return out if out.exists() else None


def page_files() -> set[str]:
    return {p["file"] for s in students() for ps in s["pages_by_pass"].values() for p in ps}


_rotation: dict[str, str] = {}


def rotation(src: Path) -> str:
    """Quarter turns that make the text upright (period 6 photos were taken every which
    way; the period 5 ones were already upright). Read once from the text with OCR and
    kept in <data dir>/images/rotation.json."""
    if PERIOD == "5":
        return "0"
    key = str(src.relative_to(RAW_DIR))
    store_p = DATA_DIR / "images" / "rotation.json"
    with _lock:
        if not _rotation and store_p.exists():
            _rotation.update(json.loads(store_p.read_text()))
        if key in _manual_turns():
            return _manual_turns()[key]
        if key in _rotation:
            return _rotation[key]
    tool = _ocr_binary()
    rot = "0"
    if tool:
        r = subprocess.run([str(tool), "page", str(src)], capture_output=True, text=True)
        try:
            res = json.loads(r.stdout)
            rot = str(_upright(res.get("rotation", 0), res.get("lines", []),
                               _kind_of(key)))
        except json.JSONDecodeError:
            pass
    with _lock:
        _rotation[key] = rot
        store_p.parent.mkdir(parents=True, exist_ok=True)
        store_p.write_text(json.dumps(_rotation, indent=1))
    return rot


def _manual_turns() -> dict:
    p = DATA_DIR / "images" / "rotation_manual.json"
    return json.loads(p.read_text()) if p.exists() else {}


def turn_page(filename: str, quarter_turns: int = 1) -> str:
    """Turn one photo clockwise for good (the app's "Turn page" button); every cached
    render of it is dropped so the tools redo it. Kept in images/rotation_manual.json,
    which wins over the automatic rotation. Returns the new rotation."""
    if filename not in page_files():
        raise KeyError(filename)
    src = RAW_DIR / filename
    new = str((int(rotation(src)) + quarter_turns) % 4)
    with _lock:
        manual = _manual_turns()
        manual[str(src.relative_to(RAW_DIR))] = new
        p = DATA_DIR / "images" / "rotation_manual.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(manual, indent=1))
    for old in (DATA_DIR / "images").glob(f"{filename}.*.jpg"):
        old.unlink()
    return new


# Printed text on each kind of sheet; other papers are often in the shot, so only the
# sheet a photo is meant to show gets a vote on which way is up.
_PRINTED = {
    "front": r"magic square lesson|calteach|uc berkeley|can you place|each row|twelve squares"
             r"|called a magic square|tracking number|group number",
    "hint": r"magic squares hint|looked at this hint|hint helped|calculate|magic squares problem",
    "reflection": r"flowchart|challenging|individually|approach the problem|used the hints"
                  r"|tracking number|group number",
}


def _kind_of(filename: str) -> str:
    for s in students():
        for p in s.get("pages", []):
            if p["file"] == filename:
                return "front" if p["kind"].endswith("front") else \
                    "hint" if "hint" in p["kind"] else "reflection"
    return "front"


def _upright(rot: int, lines: list[dict], kind: str = "front") -> int:
    """Quarter turns (clockwise) that make the page upright, on top of `rot`.

    Vision reads text lying on its side or upside down, so the helper's own choice of
    rotation can leave the page turned. Each line's reading direction (dir, from the
    text's top-left to top-right corner) says which way the page is turned; the printed
    lines of the sheet the photo is meant to show vote. Scrap pages with no printed text
    keep the helper's rotation; turn those by hand in the app if needed."""
    pat = _PRINTED.get(kind, _PRINTED["front"])
    voters = [ln for ln in lines if ln.get("dir") and re.search(pat, ln.get("text", ""), re.I)]
    if not voters:
        voters = [ln for ln in lines if ln.get("dir") and len(ln.get("text", "")) >= 8]
    if not voters:
        return rot
    norm = lambda v: (v[0] / (abs(v[0]) + abs(v[1]) or 1), v[1] / (abs(v[0]) + abs(v[1]) or 1))
    dx = sum(norm(ln["dir"])[0] for ln in voters)
    dy = sum(norm(ln["dir"])[1] for ln in voters)
    if abs(dx) >= abs(dy):
        turn = 0 if dx > 0 else 2          # reads left to right: upright; else upside down
    else:
        turn = 3 if dy > 0 else 1          # reads downward: the top is on the right
    return (rot + turn) % 4


def page_image(filename: str, max_side: int = 3000) -> Path | None:
    """Upright JPEG of one raw photo, cached in <data dir>/images/."""
    if filename not in page_files():
        return None
    src = RAW_DIR / filename
    dest = DATA_DIR / "images" / f"{filename}.{max_side}.jpg"
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tool = _ocr_binary()
    if tool:
        subprocess.run([str(tool), "save", str(src), rotation(src), str(dest), "0", "0", "1",
                        "1", str(max_side)], capture_output=True)
    if not dest.exists():  # fall back to macOS sips (keeps the EXIF orientation tag)
        subprocess.run(["sips", "-s", "format", "jpeg", "-Z", str(max_side), str(src),
                        "--out", str(dest)], capture_output=True)
    return dest if dest.exists() else None
