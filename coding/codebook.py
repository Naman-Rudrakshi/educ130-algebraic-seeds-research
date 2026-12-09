"""The codebook, in one place: code values, field definitions and output columns.

Both coding tools read this module. The manual app builds its dropdowns and help
text from FIELDS; the automated coder builds its JSON schema from the same lists,
so the two can only ever produce the same codes. Change the codebook here, and
bump CODEBOOK_VERSION when you do.
"""
from __future__ import annotations

CODEBOOK_VERSION = "1.3"
# 1.3 (period 6): seed_*_phase derived from filled_at_mid: did each seed show up before
#      the mid-period photo (working alone) or after it (in groups)?
# 1.3: rows_of_15_evidence (warm-up) and seed_evens (worksheet) removed; seed_pairs is a
#      judgment (one deliberate pair is enough), no longer "3 of 4 pairs";
#      magic_sum_method and ms_evidence removed (too ambiguous; seed_15 records 15);
#      a correct square counts for seed_center5 and seed_pairs like any other box.
# 1.2: strategy_type and latency_15 replaced by one "where did it first show up" code per
#      seed (seed_15, seed_center5, seed_pairs, seed_evens, seed_rule); n_seeds and
#      first_seed_box derived from them.
# 1.1: warm-up items after Q2 dropped (wu_q3_parity, wu_q4_*), too slow to code by hand;
#      period 6 hint pass added (hint_version, hint_used, hint_helped, hint_calc,
#      hint_correct, hint_notes) and filled_at_mid on boxes.

# ---------------------------------------------------------------- code values

# Warm-up items (section 3.4). REUSE applies to Q2 only.
WU_Q1 = ["PAIR", "SEQ", "OTHER", "ANS", "NONE", "UNK"]
WU_Q2 = ["PAIR", "REUSE", "SEQ", "OTHER", "ANS", "NONE", "UNK"]
WU_CODE_TEXT = {
    "PAIR": "Arrows, brackets or circles joining numbers that sum to 10; sub-totals of 10 "
            "(\"10+10+10+10+5\"); a note like \"they all make 10\"",
    "REUSE": "(Q2 only) 45 linked to Q1: \"same as #1\", an arrow or = to Q1, or 45 with no "
             "work right after Q1 was worked",
    "SEQ": "Running totals, left-to-right adding, column addition, no grouping into 10s",
    "OTHER": "Grouping not by 10s (e.g., 1+2+3, 4+5+6, 7+8+9) or n(n+1)/2",
    "ANS": "Answer with no work",
    "NONE": "Visible and blank",
    "UNK": "Missing or unreadable",
}
CORRECT_45 = ["1", "0"]              # left blank = no answer
BINARY = ["0", "1", "UNK"]

# Seeds (section 3.6, replaces the strategy type). One code per seed: where it first
# shows up. A box number is the box_order of the first box where it shows up; PAGE means
# it shows up only outside the boxes; NO means nowhere.
MAX_BOX = 20                         # student-drawn grids can take box_order past 12
SEED_PLACES = [str(i) for i in range(1, MAX_BOX + 1)] + ["PAGE", "NO", "UNK"]
SEED_LABELS = {**{str(i): f"box {i}" for i in range(1, MAX_BOX + 1)},
               "PAGE": "page only", "NO": "not seen", "UNK": "can't tell"}
SEED_TEXT = {**{str(i): f"First shows up in box {i} (box_order)" for i in range(1, MAX_BOX + 1)},
             "PAGE": "Never in a box, but on the page: a note, scratch work, the hint card",
             "NO": "Nowhere on the pages",
             "UNK": "Pages missing or unreadable"}
SEED_GUIDE = (
    "Pick the first box (in box_order) where the seed shows up, even if it is also written "
    "somewhere else. Pick \"page only\" only when no box has it but the page does (\"5 goes "
    "in the middle\" written in the margin). Whether the student kept using it afterwards is "
    "not part of this code: the measures (center5_rate, pairs_mean) show that. "
    "A correct square counts like any other box: if the solved box is the first (or only) box with 5 in the center or with opposite pairs making 10, the seed emerges at that box."
)

WARMUP_GUIDE = (
    "Edge cases: both PAIR and SEQ visible → PAIR, note the switch. REUSE with a wrong or "
    "different number → still REUSE (correctness is recorded separately). Checkmarks that don't "
    "join numbers into 10s are not PAIR. Pairing visible in Q1 (e.g., the student pairs 1+9, "
    "2+8 from the in-order list) → PAIR, note it (strong evidence)."
)

HINT_GUIDE = (
    "The hint card (period 6 only) has two tick boxes, \"Please shade this box if you looked "
    "at this hint\" and \"Please shade this box if this hint helped you with your solution\", "
    "and a sum to calculate. It comes in two versions, printed at the top right: Version A "
    "asks \"Calculate: 1 + 2 + 3 + 4 + 5 + 6 + 7 + 8 + 9\" (like warm-up Q1); Version B asks "
    "\"Calculate: 1 + 9 + 2 + 8 + 3 + 7 + 4 + 6 + 5\" (like warm-up Q2, already in pairs). "
    "Students without a hint card in the photos get hint_card = 0 and every hint code blank. "
    "A box counts as shaded if it is filled, ticked or crossed. hint_calc uses the warm-up "
    "categories (PAIR, SEQ, OTHER, ANS, NONE, UNK) for the work on the card (front or back) "
    "or right beside it, whichever version it is."
)

# ---------------------------------------------------------------- judged fields

# Which passes each class period has. Period 6 had no warm-up; it had hint cards instead.
PERIOD_PASSES = {"5": ["worksheet", "warmup"], "6": ["worksheet", "hint"]}
PASS_LABELS = {"worksheet": "Worksheet pass", "warmup": "Warm-up pass", "hint": "Hint pass"}
PASSES = PERIOD_PASSES["5"]
HINT_SHADED = ["1", "0", "UNK"]      # left blank = no hint card

# One entry per judged field, in output order. type: enum | int | text.
# "evidence" names the free-text column that holds this code's evidence.
FIELDS: list[dict] = [
    # Worksheet pass (boxes are coded in the same pass).
    {"name": "seed_15", "pass": "worksheet", "type": "enum", "values": SEED_PLACES,
     "value_text": SEED_TEXT, "value_labels": SEED_LABELS, "seed": True,
     "label": "Seed: 15 as the target",
     "help": "15 marked as what every line must sum to (\"= 15\" beside a line, line sums checked against 15). A trial line that happens to sum to 15 doesn't count.",
     "guide": SEED_GUIDE},
    {"name": "seed_center5", "pass": "worksheet", "type": "enum", "values": SEED_PLACES,
     "value_text": SEED_TEXT, "value_labels": SEED_LABELS, "seed": True,
     "label": "Seed: 5 in the center",
     "help": "A 5 in the center cell (c5), in any box, including a final correct square.",
     "guide": SEED_GUIDE},
    {"name": "seed_pairs", "pass": "worksheet", "type": "enum", "values": SEED_PLACES,
     "value_text": SEED_TEXT, "value_labels": SEED_LABELS, "seed": True,
     "label": "Seed: opposite pairs make 10",
     "help": "The student deliberately puts numbers that add to 10 on opposite sides of the center (c1+c9, c2+c8, c3+c7, c4+c6). One pair is enough when the box makes it clear it was on purpose, e.g. a box with only the middle row 3, 5, 7 filled, or a note that opposites add to 10. A full box where one pair happens to make 10 and the others don't is not it. A correct square counts (all four pairs make 10).",
     "guide": SEED_GUIDE},
    {"name": "seed_rule", "pass": "worksheet", "type": "enum", "values": SEED_PLACES,
     "value_text": SEED_TEXT, "value_labels": SEED_LABELS, "seed": True,
     "label": "Seed: other written rule",
     "help": "Any other written rule about where numbers go (\"9 and 8 can't be in the same row\"). Box = written beside that box.",
     "guide": SEED_GUIDE},
    {"name": "ws_notes", "pass": "worksheet", "type": "text",
     "label": "Worksheet notes", "help": "Anything else about this student's worksheet."},

    # Warm-up pass.
    {"name": "wu_present", "pass": "warmup", "type": "enum", "values": ["1", "0"],
     "label": "Warm-up present", "help": "1 if any warm-up work is visible, else 0. With 0, Q1 and Q2 are exported as "
             "NONE and their correctness as blank, whatever is entered below."},
    {"name": "wu_q1", "pass": "warmup", "type": "enum", "values": WU_Q1,
     "value_text": WU_CODE_TEXT, "evidence": "wu_q1_evidence",
     "label": "Q1 (1+2+…+9)", "help": "How the student worked Q1.", "guide": WARMUP_GUIDE},
    {"name": "wu_correct_q1", "pass": "warmup", "type": "enum", "values": CORRECT_45,
     "label": "Q1 correct", "help": "1 if the answer is 45, 0 otherwise, blank if none."},
    {"name": "wu_q2", "pass": "warmup", "type": "enum", "values": WU_Q2,
     "value_text": WU_CODE_TEXT, "evidence": "wu_q2_evidence",
     "label": "Q2 (1+9+2+8+…+5)", "help": "How the student worked Q2.", "guide": WARMUP_GUIDE},
    {"name": "wu_correct_q2", "pass": "warmup", "type": "enum", "values": CORRECT_45,
     "label": "Q2 correct", "help": "1 if the answer is 45, 0 otherwise, blank if none."},
    {"name": "wu_notes", "pass": "warmup", "type": "text",
     "label": "Warm-up notes", "help": "Anything else about the warm-up."},

    # Hint pass (period 6). Blank when the student has no hint card.
    {"name": "hint_version", "pass": "hint", "type": "enum", "values": ["A", "B", "UNK"],
     "blank_ok": True, "label": "Hint card version",
     "help": "Printed at the top right. A: 1+2+…+9. B: 1+9+2+8+3+7+4+6+5. Blank if there is "
             "no hint card.", "guide": HINT_GUIDE},
    {"name": "hint_used", "pass": "hint", "type": "enum", "values": HINT_SHADED,
     "blank_ok": True, "label": "Looked at the hint",
     "help": "1 if the box \"shade this box if you looked at this hint\" is shaded, 0 if not; "
             "blank if there is no hint card.", "guide": HINT_GUIDE},
    {"name": "hint_helped", "pass": "hint", "type": "enum", "values": HINT_SHADED,
     "blank_ok": True, "label": "Hint helped",
     "help": "1 if the box \"shade this box if this hint helped you\" is shaded, 0 if not; "
             "blank if there is no hint card.", "guide": HINT_GUIDE},
    {"name": "hint_calc", "pass": "hint", "type": "enum", "values": WU_Q1,
     "value_text": WU_CODE_TEXT, "evidence": "hint_calc_evidence", "blank_ok": True,
     "label": "Hint calculation",
     "help": "How the student worked the card's \"Calculate\" sum (warm-up categories); "
             "blank if there is no hint card.", "guide": HINT_GUIDE + "\n" + WARMUP_GUIDE},
    {"name": "hint_correct", "pass": "hint", "type": "enum", "values": CORRECT_45,
     "label": "Hint calculation correct", "help": "1 if the answer is 45, 0 otherwise, blank if none."},
    {"name": "hint_notes", "pass": "hint", "type": "text",
     "label": "Hint notes", "help": "Anything else about the hint card."},
]
FIELD_BY_NAME = {f["name"]: f for f in FIELDS}

# Codes derived by a fixed rule, not judged. Each is shown with the pass named here.
# pair_evidence comes from the warm-up codes; hint_card (a hint card is among the photos)
# and n_boxes_mid (boxes with filled_at_mid = 1) are filled in by store.compute.
SEED_NAMES = ["seed_15", "seed_center5", "seed_pairs", "seed_rule"]
DERIVED_BY_PERIOD = {"5": {"n_seeds": "worksheet", "first_seed_box": "worksheet",
                           "pair_evidence": "warmup"},
                     "6": {"n_seeds": "worksheet", "first_seed_box": "worksheet",
                           "hint_card": "hint", "n_boxes_mid": "worksheet",
                           "seed_15_phase": "worksheet", "seed_center5_phase": "worksheet",
                           "seed_pairs_phase": "worksheet"}}
DERIVED = list(DERIVED_BY_PERIOD["5"])
DERIVED_TEXT = {
    "n_seeds": "seeds that show up anywhere (a box or the page); blank until all 5 are coded",
    "first_seed_box": "earliest box among the seed codes; blank if no seed is in a box",
    "pair_evidence": "derived from wu_q1 / wu_q2",
    "hint_card": "1 if a hint card is among this student's photos (from the mapping)",
    "n_boxes_mid": "boxes with filled_at_mid = 1 (already filled in the mid-period photo)",
    **{f"{s}_phase": "ALONE if the seed's first box was already filled in the mid-period photo "
                     "(before students moved into groups), GROUP if it wasn't, ? if the mid "
                     "photo doesn't show that box; blank if the seed isn't in a box or there is "
                     "no mid photo" for s in ("seed_15", "seed_center5", "seed_pairs")},
}


def fields(period: str = "5") -> list[dict]:
    out = [f for f in FIELDS if f["pass"] in PERIOD_PASSES[period]]
    return out


def derive_seeds(codes: dict) -> dict:
    v = [codes.get(n) or "" for n in SEED_NAMES]
    boxes = [int(x) for x in v if x.isdigit()]
    return {"n_seeds": None if "" in v else sum(x.isdigit() or x == "PAGE" for x in v),
            "first_seed_box": min(boxes) if boxes else None}


def normalize(codes: dict) -> dict:
    """One rule for both coders, applied on export (saved codes are never changed):
    no warm-up work (wu_present = 0) means Q1 and Q2 are NONE and their correctness blank."""
    if codes.get("wu_present") == "0":
        return {**codes, "wu_q1": "NONE", "wu_q2": "NONE",
                "wu_correct_q1": "", "wu_correct_q2": ""}
    return codes


def derive(codes: dict) -> dict:
    """pair_evidence: 1 if Q1 or Q2 is PAIR; 0 if attempted and neither is PAIR;
    blank if neither was attempted."""
    q = [codes.get("wu_q1") or "", codes.get("wu_q2") or ""]
    if "PAIR" in q:
        pe = 1
    elif any(v and v not in ("NONE", "UNK") for v in q):
        pe = 0
    else:
        pe = None
    return {"pair_evidence": pe}


# ---------------------------------------------------------------- output columns

BOX_COLUMNS = ["tracking", "group", "box_id", "box_order", "order_source", "cells",
               "checked_sums", "flag_invalid", "flag_copy", "notes", "coder"]
# Period 6 only: whether the box already had digits in the mid-period photo:
# 1 / 0 / ? (that part of the sheet isn't visible) / blank (no mid-period photo).
FILLED_AT_MID = ["1", "0", "?"]


def box_columns(period: str = "5") -> list[str]:
    if period == "6":
        i = BOX_COLUMNS.index("notes")
        return BOX_COLUMNS[:i] + ["filled_at_mid"] + BOX_COLUMNS[i:]
    return list(BOX_COLUMNS)

MEASURE_COLUMNS = ["n_boxes", "mean_fill", "center5_rate", "pairs_max", "pairs_mean",
                   "latency_center5", "change_mean", "change_sym_mean", "checked_rate",
                   "solved_box", "latency_solved", "parity_rate", "flag_manual"]


MEASURE_TEXT = {
    "n_boxes": "Number of filled boxes (at least one digit; '?' counts as blank)",
    "mean_fill": "Mean number of filled cells per filled box",
    "center5_rate": "(# filled boxes with c5 = 5) ÷ (# filled boxes with c5 filled)",
    "pairs_max": "Max over filled boxes of pairs (c1,c9),(c2,c8),(c3,c7),(c4,c6) both filled "
                 "and summing to 10 (0–4)",
    "pairs_mean": "Mean over filled boxes of the same pair count",
    "latency_center5": "box_order of the first box with c5 = 5; empty if never",
    "change_mean": "Mean number of cells that differ between consecutive filled boxes in "
                   "box_order (copies score 0); empty if < 2 filled boxes",
    "change_sym_mean": "Same, minimised over the 8 rotations/reflections of the later box",
    "checked_rate": "Boxes with checked_sums = 1 ÷ filled boxes",
    "solved_box": "1 if any box uses 1–9 exactly once and all 8 lines sum to 15",
    "latency_solved": "box_order of the first correct box",
    "parity_rate": "Boxes with even digits in all 4 corners ÷ boxes with all 4 corners filled",
    "flag_manual": "1 if a '?' could change a result (e.g., the center of an otherwise "
                   "correct square)",
}


def student_columns(period: str = "5") -> list[str]:
    cols = ["tracking", "group"]
    for f in fields(period):
        cols.append(f["name"])
        if f.get("evidence"):
            cols.append(f["evidence"])
    cols += list(DERIVED_BY_PERIOD[period]) + MEASURE_COLUMNS + [
        "coder", "codebook_version", "timestamp", "model", "prompt_hash"]
    return cols


def as_json(period: str = "5") -> dict:
    """Everything a UI or a model schema needs."""
    passes = PERIOD_PASSES[period]
    return {"version": CODEBOOK_VERSION, "period": period, "passes": passes,
            "pass_labels": {p: PASS_LABELS[p] for p in passes}, "fields": fields(period),
            "derived": DERIVED_BY_PERIOD[period], "derived_text": DERIVED_TEXT,
            "measures": MEASURE_COLUMNS, "measure_text": MEASURE_TEXT,
            "filled_at_mid": FILLED_AT_MID if period == "6" else None}
