"""Agreement between the human and automated coders.

Reads boxes_human.csv, boxes_auto.csv, students_human.csv and students_auto.csv from
coding_data/output/ (press Export in Tool 1 first; Tool 2 exports on its own) and writes
everything to coding_data/output/compare/. It only reads the coders' files: it never
writes to them.

    python3 coding/compare.py              # period 5
    python3 coding/compare.py --period 6   # period 6 (also filled_at_mid per box)

Reports:
  * transcription: cell-by-cell percent agreement, overall and per student, and every
    disagreeing cell with the path of its box crop
  * each categorical code: Cohen's kappa, percent agreement, confusion matrix
  * seed codes: agreement on the kind of answer as well (a box / page only / not seen),
    so "box 3 vs box 4" shows apart from "box 3 vs not seen"
  * disagreements.csv: student, code, human value, auto value, auto evidence, for you
    to resolve
A student counts for a pass only once the human coder has coded that pass.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import codebook
import store

BLANK = "(blank)"


# ---------------------------------------------------------------- statistics

def percent_agreement(a: list, b: list) -> float | None:
    return sum(x == y for x, y in zip(a, b)) / len(a) if a else None


def cohen_kappa(a: list, b: list) -> float | None:
    """Unweighted Cohen's kappa; None when undefined (no items, or chance agreement 1)."""
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return None if pe == 1 else (po - pe) / (1 - pe)


def weighted_kappa(a: list, b: list, order: list) -> float | None:
    """Linearly weighted kappa for ordinal codes listed in `order` (low to high)."""
    n = len(a)
    k = len(order)
    if n == 0 or k < 2:
        return None
    idx = {c: i for i, c in enumerate(order)}
    w = lambda i, j: abs(i - j) / (k - 1)          # disagreement weight
    obs = sum(w(idx[x], idx[y]) for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    exp = sum(ca[x] * cb[y] * w(idx[x], idx[y]) for x in order for y in order) / (n * n)
    return None if exp == 0 else 1 - obs / exp


def confusion(a: list, b: list) -> tuple[list[str], dict]:
    labels = sorted(set(a) | set(b), key=str)
    m = {(x, y): 0 for x in labels for y in labels}
    for x, y in zip(a, b):
        m[(x, y)] += 1
    return labels, m


# ---------------------------------------------------------------- io

def read_csv(p: Path) -> list[dict]:
    if not p.exists():
        raise SystemExit(f"Missing {p}. Export from Tool 1 / run Tool 2 first.")
    with open(p, newline="") as fh:
        return list(csv.DictReader(fh))


def boxes_source(tracking: str) -> str:
    """Where the auto record's boxes came from: "human" (copied) or "model" (transcribed)."""
    p = store.DATA_DIR / "auto" / f"{tracking}.json"
    return json.loads(p.read_text()).get("boxes_source", "model") if p.exists() else "model"


def auto_evidence(tracking: str) -> dict:
    """Per-code evidence from the auto coder's record (read only)."""
    p = store.DATA_DIR / "auto" / f"{tracking}.json"
    return json.loads(p.read_text()).get("auto_evidence", {}) if p.exists() else {}


def cells_of(s: str) -> list[str]:
    s = (s or "").strip() or "_,_,_/_,_,_/_,_,_"
    return [c.strip() or "_" for c in s.replace("/", ",").split(",")]


def fmt(v) -> str:
    return "" if v is None else f"{v:.3f}" if isinstance(v, float) else str(v)


# ---------------------------------------------------------------- main

PASS_KEY = {"worksheet": "seed_15", "warmup": "wu_present",  # coded once this is set
            "hint": "hint_version"}


def coded(row: dict, pass_: str) -> bool:
    """The human has coded this pass (a student without a hint card counts as coded:
    every hint code is blank by rule)."""
    if pass_ == "hint" and row.get("hint_card") == "0":
        return True
    return bool(row.get(PASS_KEY[pass_]))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Human vs auto agreement")
    ap.add_argument("--dir", help="folder with the CSVs (default <data dir>/output)")
    ap.add_argument("--period", default=None, help="class period: 5 (default) or 6")
    a = ap.parse_args(argv)
    if a.period:
        store.use_period(a.period)
    src = Path(a.dir) if a.dir else store.DATA_DIR / "output"
    out = src / "compare"
    out.mkdir(parents=True, exist_ok=True)

    hs = {r["tracking"]: r for r in read_csv(src / "students_human.csv")}
    au = {r["tracking"]: r for r in read_csv(src / "students_auto.csv")}
    both = [t for t in hs if t in au]
    report = [f"# Human vs auto agreement (period {store.PERIOD})\n",
              f"Students in both files: {len(both)} ({', '.join(both)})\n"]

    # ---- transcription (worksheet pass students only)
    coded_ws = [t for t in both if coded(hs[t], "worksheet")]
    copied = [t for t in coded_ws if boxes_source(t) == "human"]
    coded_ws = [t for t in coded_ws if t not in copied]   # copied boxes agree by construction
    hb, ab, hm, am = {}, {}, {}, {}
    for rows, d, m in ((read_csv(src / "boxes_human.csv"), hb, hm),
                       (read_csv(src / "boxes_auto.csv"), ab, am)):
        for r in rows:
            d.setdefault(r["tracking"], {})[int(r["box_id"])] = r["cells"]
            if "filled_at_mid" in r:
                m.setdefault(r["tracking"], {})[int(r["box_id"])] = r["filled_at_mid"] or BLANK
    cell_rows, per_student, agree, total, nb_agree, nb_total = [], [], 0, 0, 0, 0
    for t in coded_ws:
        s_agree = s_total = s_nb_agree = s_nb_total = 0
        for bid in sorted(set(hb.get(t, {})) | set(ab.get(t, {}))):
            h, x = cells_of(hb.get(t, {}).get(bid)), cells_of(ab.get(t, {}).get(bid))
            for i, (hv, av) in enumerate(zip(h, x)):
                s_total += 1
                s_agree += hv == av
                if not (hv == "_" and av == "_"):
                    s_nb_total += 1
                    s_nb_agree += hv == av
                if hv != av:
                    crop = store.DATA_DIR / "auto_runs" / "pages" / t / f"box_{bid:02d}.jpg"
                    cell_rows.append({"tracking": t, "box_id": bid, "cell": f"c{i + 1}",
                                      "human": hv, "auto": av,
                                      "crop": str(crop) if crop.exists() else ""})
        per_student.append({"tracking": t, "cells": s_total, "agree": s_agree,
                            "pct": fmt(s_agree / s_total if s_total else None),
                            "written_cells": s_nb_total, "written_agree": s_nb_agree,
                            "written_pct": fmt(s_nb_agree / s_nb_total if s_nb_total else None)})
        agree += s_agree
        total += s_total
        nb_agree += s_nb_agree
        nb_total += s_nb_total
    _write(out / "cells_by_student.csv", per_student,
           ["tracking", "cells", "agree", "pct", "written_cells", "written_agree",
            "written_pct"])
    _write(out / "cell_disagreements.csv", cell_rows,
           ["tracking", "box_id", "cell", "human", "auto", "crop"])
    report.append("## Transcription\n")
    if copied:
        report.append(f"Not compared for {len(copied)} student(s) whose auto boxes were copied "
                      f"from the human coding (--boxes human): {', '.join(copied)}.\n")
    report.append(f"Cells compared: {total} across {len(coded_ws)} students; agreement "
                  f"{fmt(agree / total if total else None)} (all cells of every box either "
                  f"coder filled or printed, blanks included).\n")
    report.append(f"Cells where at least one coder wrote something: {nb_total}; agreement "
                  f"{fmt(nb_agree / nb_total if nb_total else None)}. This is the stricter "
                  f"figure, since empty boxes inflate the first.\n")
    report.append(f"Disagreeing cells: {len(cell_rows)} (cell_disagreements.csv).\n")
    if hm:      # period 6: was each printed box already filled in the mid-period photo?
        mh, ma, mid_rows = [], [], []
        for t in coded_ws:
            for bid in range(1, store.N_PRINTED_BOXES + 1):
                x, y = hm.get(t, {}).get(bid, BLANK), am.get(t, {}).get(bid, BLANK)
                mh.append(x); ma.append(y)
                if x != y:
                    mid_rows.append({"tracking": t, "box_id": bid, "human": x, "auto": y})
        _write(out / "filled_at_mid_disagreements.csv", mid_rows,
               ["tracking", "box_id", "human", "auto"])
        labels, m = confusion(mh, ma)
        with open(out / "confusion_filled_at_mid.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["human \\ auto"] + labels)
            for hl in labels:
                w.writerow([hl] + [m[(hl, al)] for al in labels])
        report.append(f"filled_at_mid (printed boxes 1–12): n {len(mh)}, agreement "
                      f"{fmt(percent_agreement(mh, ma))}, kappa {fmt(cohen_kappa(mh, ma))} "
                      f"(filled_at_mid_disagreements.csv).\n")

    # ---- codes
    report.append("## Codes\n")
    report.append("| code | n | agreement | kappa | kind agreement (seeds) |\n|---|---|---|---|---|")
    code_rows, dis_rows = [], []
    fields = [f for f in codebook.fields(store.PERIOD) if f["type"] in ("enum", "int")]
    items = [(f["name"], f["pass"], f["type"]) for f in fields]
    if store.PERIOD == "5":
        items.append(("pair_evidence", "warmup", "derived"))
    for name, pass_, typ in items:
        ts = [t for t in both if coded(hs[t], pass_)]
        h = [hs[t].get(name, "") or BLANK for t in ts]
        x = [au[t].get(name, "") or BLANK for t in ts]
        pa = percent_agreement(h, x)
        kap = cohen_kappa(h, x) if typ != "int" else None
        kind = None
        if name in codebook.SEED_NAMES:
            k = lambda v: "box" if v.isdigit() else v
            kind = percent_agreement([k(v) for v in h], [k(v) for v in x])
        code_rows.append({"code": name, "pass": pass_, "n": len(ts), "agreement": fmt(pa),
                          "kappa": fmt(kap), "kind_agreement": fmt(kind)})
        report.append(f"| {name} | {len(ts)} | {fmt(pa)} | "
                      f"{fmt(kap) if typ != 'int' else 'n/a'} | {fmt(kind)} |")
        if typ != "int" and ts:
            labels, m = confusion(h, x)
            with open(out / f"confusion_{name}.csv", "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["human \\ auto"] + labels)
                for hl in labels:
                    w.writerow([hl] + [m[(hl, al)] for al in labels])
        for t, hv, av in zip(ts, h, x):
            if hv != av:
                ev = auto_evidence(t)
                f = codebook.FIELD_BY_NAME.get(name, {})
                key = f.get("evidence") or f"{name}_evidence"
                dis_rows.append({"tracking": t, "code": name, "human": hv, "auto": av,
                                 "auto_evidence": au[t].get(key) or ev.get(key, "")
                                 or ("derived from wu_q1/wu_q2"
                                     if name == "pair_evidence" else "")})
    _write(out / "code_agreement.csv", code_rows,
           ["code", "pass", "n", "agreement", "kappa", "kind_agreement"])
    _write(out / "disagreements.csv", dis_rows,
           ["tracking", "code", "human", "auto", "auto_evidence"])
    report.append("\nKappa is blank when it is undefined (e.g. both coders used a single "
                  "category). Confusion matrices: confusion_<code>.csv (rows human, "
                  "columns auto). Disagreements to resolve: disagreements.csv.\n")
    (out / "report.md").write_text("\n".join(report) + "\n")
    print("\n".join(report))
    print(f"Written to {out}")


def _write(p: Path, rows: list[dict], cols: list[str]):
    with open(p, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
