#!/usr/bin/env python3
"""Build the sorted photo folders for periods 5 and 6 from the mapping CSVs.

Two versions per period, side by side in sorted/:
    sorted/period_5_by_group/Group_NN/Student_NN/front__IMG_XXXX.HEIC
    sorted/period_5_by_student/Student_NN/front__IMG_XXXX.HEIC
    sorted/period_6_by_group/Group_NN/Student_NN/end_of_period/hint__YYYYMMDD_HHMMSS.jpg
    sorted/period_6_by_student/Student_NN/mid_period/front__IMG_XXXX.HEIC

Students without a group number go in No_group/. Period 5 sheets marked needs_check are
also copied to period_5_needs_review/ (NOID_ ones only there). Period 6 photos that couldn't be placed go
in period_6_needs_review/. Every file is a copy named <page>__<original name>; the raw
folders are never changed.

The mappings are plain CSVs you can edit, then rerun this script:
    coding/period5_students.csv    one row per student (front_file, back_file)
    sorter/period6_pages.csv       one row per photo (set, file, tracking, group, page)

    python3 sorter/make_folders.py
"""
from __future__ import annotations

import csv
import shutil
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sorted"
P5_RAW, P6_RAW = ROOT / "period_5_raw", ROOT / "period_6_raw"
P6_SETS = {"mid_period": "first_checkpoint", "end_of_period": "end_of_per"}


def folder(kind: str, prefix: str, value: str) -> str:
    v = (value or "").strip()
    if not v:
        return "No_group" if kind == "group" else "Unknown"
    return f"{prefix}_{int(v):02d}" if v.isdigit() else f"{prefix}_{v}"


def copy(src: Path, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def period5() -> Counter:
    """Sheets marked needs_check also go in period_5_needs_review/<tracking>/. Those with
    a tracking number stay in the student folders too; NOID_ sheets (no usable number)
    go only to review, like an unplaced period 6 photo."""
    n = Counter()
    with open(ROOT / "coding" / "period5_students.csv", newline="") as fh:
        rows = list(csv.DictReader(fh))
    review = [s for s in rows if s.get("id_status") == "needs_check"]
    for s in rows:
        stu, grp = folder("student", "Student", s["tracking"]), \
            folder("group", "Group", s["group"])
        check, noid = s in review, s["tracking"].startswith("NOID")
        for page, key in (("front", "front_file"), ("back", "back_file")):
            if not s.get(key):
                continue
            name = f"{page}__{s[key]}"
            if check:
                copy(P5_RAW / s[key], OUT / "period_5_needs_review" / s["tracking"] / name)
            if not noid:
                copy(P5_RAW / s[key], OUT / "period_5_by_group" / grp / stu / name)
                copy(P5_RAW / s[key], OUT / "period_5_by_student" / stu / name)
                n["files"] += 1
        n["review"] += check
        n["students"] += not noid
    if review:
        with open(OUT / "period_5_needs_review" / "README.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(review)
    return n


def period6() -> Counter:
    n = Counter()
    review = []
    with open(ROOT / "sorter" / "period6_pages.csv", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        src = P6_RAW / P6_SETS[r["set"]] / r["file"]
        name = f"{r['page']}__{r['file']}"
        if not r["tracking"].strip():
            copy(src, OUT / "period_6_needs_review" / r["set"] / name)
            review.append(r)
            n["review"] += 1
            continue
        stu, grp = folder("student", "Student", r["tracking"]), \
            folder("group", "Group", r["group"])
        copy(src, OUT / "period_6_by_group" / grp / stu / r["set"] / name)
        copy(src, OUT / "period_6_by_student" / stu / r["set"] / name)
        n["files"] += 1
    n["students"] = len({r["tracking"] for r in rows if r["tracking"].strip()})
    if review:
        with open(OUT / "period_6_needs_review" / "README.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(review)
    return n


def main():
    for d in ("period_5_by_group", "period_5_by_student", "period_5_needs_review",
              "period_6_by_group",
              "period_6_by_student", "period_6_needs_review"):
        shutil.rmtree(OUT / d, ignore_errors=True)   # rebuilt from the CSVs every run
    p5, p6 = period5(), period6()
    print(f"Period 5: {p5['students']} students, {p5['files']} photos placed, "
          f"{p5['review']} sheets to review")
    print(f"Period 6: {p6['students']} students, {p6['files']} photos placed, "
          f"{p6['review']} to review")
    print(f"Folders in {OUT}")


if __name__ == "__main__":
    main()
