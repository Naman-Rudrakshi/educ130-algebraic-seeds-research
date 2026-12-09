"""Unit tests for measures.py with hand-made boxes.  Run: python3 -m pytest coding/tests"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import codebook  # noqa: E402
from measures import (SYMMETRIES, Box, annotate, canonical, change_count,  # noqa: E402
                      change_sym, format_cells, is_invalid, is_magic,
                      order_problems, pairs_count, parse_cells, student_measures, transform)

SOLVED = "2,7,6/9,5,1/4,3,8"
SOLVED_ROT = "4,9,2/3,5,7/8,1,6"      # SOLVED rotated 90° clockwise
EMPTY = "_,_,_/_,_,_/_,_,_"


def box(i, text, **kw):
    return Box(box_id=i, cells=parse_cells(text), **kw)


# ---------------------------------------------------------------- cells

def test_parse_and_format_round_trip():
    for t in [SOLVED, EMPTY, "1,?,_/_,5,_/10,_,0"]:
        assert format_cells(parse_cells(t)) == t
    assert parse_cells("1,?,_/_,5,_/_,_,_")[:3] == [1, "?", None]


@pytest.mark.parametrize("bad", ["1,2,3/4,5,6", "1,2/3,4,5/6,7,8", "a,_,_/_,_,_/_,_,_"])
def test_parse_rejects_malformed(bad):
    with pytest.raises(ValueError):
        parse_cells(bad)


def test_symmetries_are_the_eight_distinct_ones():
    assert len({tuple(p) for p in SYMMETRIES}) == 8
    assert format_cells(transform(parse_cells(SOLVED), SYMMETRIES[2])) == SOLVED_ROT


# ---------------------------------------------------------------- one box

def test_correct_square():
    c = parse_cells(SOLVED)
    assert is_magic(c) and not is_invalid(c)
    assert pairs_count(c) == 4
    assert is_magic(parse_cells(SOLVED_ROT))


def test_not_magic_when_a_line_is_off():
    assert not is_magic(parse_cells("2,7,6/9,5,1/4,8,3"))


def test_invalid_box():
    assert is_invalid(parse_cells("1,1,_/_,_,_/_,_,_"))         # repeated digit
    assert is_invalid(parse_cells("10,_,_/_,_,_/_,_,_"))        # outside 1-9
    assert is_invalid(parse_cells("0,_,_/_,_,_/_,_,_"))
    assert not is_invalid(parse_cells("1,?,?/_,_,_/_,_,_"))     # '?' never repeats


def test_change_counts():
    a, b = parse_cells(SOLVED), parse_cells(SOLVED_ROT)
    assert change_count(a, a) == 0
    assert change_count(a, b) == 8                 # only the center stays
    assert change_sym(a, b) == 0                   # but it is a rotation
    # blank vs digit differs, blank vs blank and '?' vs blank do not
    assert change_count(parse_cells("1,_,?/_,_,_/_,_,_"), parse_cells("_,_,_/_,_,_/_,_,_")) == 1


def test_canonical_matches_rotations_and_reflections_only():
    s = parse_cells(SOLVED)
    for p in SYMMETRIES:
        assert canonical(transform(s, p)) == canonical(s)
    assert canonical(parse_cells("2,7,6/9,5,1/4,8,3")) != canonical(s)


# ---------------------------------------------------------------- a sheet

def test_partial_boxes_default_order_and_measures():
    boxes = [box(1, "_,_,_/_,5,_/_,_,_"),
             box(2, EMPTY),                                  # skipped
             box(3, "8,_,_/_,5,_/_,_,2", checked_sums=1),
             box(4, "1,2,3/4,6,_/_,_,_")]
    m = student_measures(boxes)
    assert [b.box_order for b in boxes] == [1, None, 2, 3]
    assert m["n_boxes"] == 3
    assert m["mean_fill"] == pytest.approx((1 + 3 + 5) / 3)
    assert m["center5_rate"] == pytest.approx(2 / 3)
    assert m["latency_center5"] == 1
    assert (m["pairs_max"], m["pairs_mean"]) == (1, pytest.approx(1 / 3))
    assert m["change_mean"] == pytest.approx((2 + 6) / 2)    # 1→3: c1, c9 ; 3→4: six cells
    assert m["checked_rate"] == pytest.approx(1 / 3)
    assert m["solved_box"] == 0 and m["latency_solved"] is None
    assert m["parity_rate"] is None                           # no box has 4 corners
    assert m["flag_manual"] == 0


def test_change_mean_by_hand():
    # box 3 vs box 4: c1 8→1, c2 _→2, c3 _→3, c4 _→4, c5 5→6, c9 2→_  = 6 cells
    assert change_count(parse_cells("8,_,_/_,5,_/_,_,2"), parse_cells("1,2,3/4,6,_/_,_,_")) == 6


def test_solved_after_tries_with_rotated_copy():
    boxes = [box(1, "2,7,6/9,5,1/4,8,3"),        # wrong: middle column sums to 20
             box(2, SOLVED),
             box(3, SOLVED_ROT),                   # rotation: not a copy
             box(4, SOLVED)]                       # exact repeat of box 2: a copy
    m = student_measures(boxes)
    assert [b.flag_copy for b in boxes] == [0, 0, 0, 1]
    assert m["solved_box"] == 1 and m["latency_solved"] == 2
    assert m["center5_rate"] == 1 and m["latency_center5"] == 1
    # 1→2: c8, c9 swapped = 2; 2→3 rotation: 8 plain / 0 sym; 3→4 copy: 0
    assert m["change_mean"] == pytest.approx((2 + 8 + 0) / 3)
    assert m["change_sym_mean"] == pytest.approx((2 + 0 + 0) / 3)
    assert m["parity_rate"] == pytest.approx(3 / 4)      # box 1 has an odd corner (3)
    assert m["pairs_max"] == 4


def test_invalid_box_counts_everywhere_except_solved():
    boxes = [box(1, "2,7,6/9,5,1/4,3,3")]          # 3 twice, c9 wrong
    m = student_measures(boxes)
    assert boxes[0].flag_invalid == 1
    assert m["n_boxes"] == 1 and m["center5_rate"] == 1
    assert m["solved_box"] == 0


def test_question_mark_cells():
    # '?' counts as blank for filling and center...
    only_q = [box(1, "?,_,_/_,?,_/_,_,_")]
    m = student_measures(only_q)
    assert m["n_boxes"] == 0
    assert m["flag_manual"] == 1                    # but reading it could fill a box
    # the center of an otherwise correct square
    m = student_measures([box(1, "2,7,6/9,?,1/4,3,8")])
    assert m["solved_box"] == 0 and m["flag_manual"] == 1
    assert m["center5_rate"] is None                 # c5 not filled
    # no '?' at all
    m = student_measures([box(1, SOLVED)])
    assert m["flag_manual"] == 0


def test_evidence_order_is_kept_and_duplicates_reported():
    boxes = [box(1, "1,_,_/_,_,_/_,_,_", box_order=2, order_source="evidence"),
             box(2, "2,_,_/_,_,_/_,_,_", box_order=1, order_source="evidence")]
    annotate(boxes)
    assert [b.box_order for b in boxes] == [2, 1]
    assert student_measures(boxes)["change_mean"] == 1          # c1: 2 → 1
    boxes[1].box_order = 2
    assert order_problems(boxes) == ["box_order 2 is used more than once"]


def test_empty_sheet():
    m = student_measures([box(i, EMPTY) for i in range(1, 13)])
    assert m["n_boxes"] == 0 and m["solved_box"] == 0
    assert m["mean_fill"] is None and m["change_mean"] is None


# ---------------------------------------------------------------- codebook

def test_derived_pair_evidence():
    assert codebook.derive({"wu_q1": "SEQ", "wu_q2": "PAIR"})["pair_evidence"] == 1
    assert codebook.derive({"wu_q1": "SEQ", "wu_q2": "ANS"})["pair_evidence"] == 0
    assert codebook.derive({"wu_q1": "NONE", "wu_q2": "UNK"})["pair_evidence"] is None
    assert codebook.derive({})["pair_evidence"] is None


def test_student_columns_cover_every_field_once():
    for period, passes in codebook.PERIOD_PASSES.items():
        cols = codebook.student_columns(period)
        assert len(cols) == len(set(cols))
        for f in codebook.FIELDS:
            assert (f["name"] in cols) == (f["pass"] in passes), (period, f["name"])
        for m in codebook.MEASURE_COLUMNS:
            assert m in cols
    assert "wu_q3_parity" not in codebook.student_columns("5")      # dropped in 1.1
    assert "filled_at_mid" in codebook.box_columns("6")
    assert "filled_at_mid" not in codebook.box_columns("5")


def test_seed_boxes_use_box_order():
    from measures import seed_boxes
    boxes = [box(1, "2,_,4/_,3,_/6,_,8"),                   # evens in corners, no 5
             box(2, EMPTY),
             box(3, "_,_,_/_,5,_/_,_,_"),
             box(4, "2,9,4/7,5,3/6,1,8")]                   # 3+ pairs
    annotate(boxes)
    assert seed_boxes(boxes) == {"seed_center5": 2, "seed_pairs": 1}   # 2+8, 4+6
    # one deliberate pair is enough; a full box with one chance pair is not
    one_row = [box(1, "1,2,3/4,5,7/8,9,6"), box(2, "_,_,_/3,5,7/_,_,_")]
    annotate(one_row)
    assert seed_boxes(one_row)["seed_pairs"] == 2
    assert seed_boxes([box(1, EMPTY)]) == {"seed_center5": None, "seed_pairs": None}


def test_derived_seed_counts():
    full = {"seed_15": "4", "seed_center5": "2", "seed_pairs": "PAGE",
            "seed_rule": "UNK"}
    assert codebook.derive_seeds(full) == {"n_seeds": 3, "first_seed_box": 2}
    assert codebook.derive_seeds({**full, "seed_rule": ""})["n_seeds"] is None
    assert codebook.derive_seeds({k: "NO" for k in full}) == {"n_seeds": 0,
                                                             "first_seed_box": None}


def test_no_warmup_is_none_for_both_coders():
    assert codebook.normalize({"wu_present": "0", "wu_q1": "", "wu_correct_q1": "0"}) == {
        "wu_present": "0", "wu_q1": "NONE", "wu_q2": "NONE",
        "wu_correct_q1": "", "wu_correct_q2": ""}
    kept = {"wu_present": "1", "wu_q1": "PAIR"}
    assert codebook.normalize(kept) == kept
