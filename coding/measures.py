"""Computed measures (codebook section 3.3), shared by the manual and automated coders.

Pure Python, no dependencies. A box's cells are a list of 9 values in reading order
(c1..c9): an int for a digit, "?" for illegible, None for blank.

    cells = parse_cells("2,7,6/9,5,1/4,3,8")
    boxes = [Box(box_id=1, cells=cells, checked_sums=1), ...]
    annotate(boxes)                       # default box_order, flag_invalid, flag_copy
    student_measures(boxes)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product
from statistics import mean
from typing import Union

Cell = Union[int, str, None]
ILLEGIBLE = "?"

LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8),      # rows
         (0, 3, 6), (1, 4, 7), (2, 5, 8),      # columns
         (0, 4, 8), (2, 4, 6)]                 # diagonals
OPPOSITE_PAIRS = [(0, 8), (1, 7), (2, 6), (3, 5)]
CORNERS = (0, 2, 6, 8)
CENTER = 4


def _symmetries() -> list[list[int]]:
    """The 8 rotations/reflections of a 3x3 grid, as index permutations:
    transformed[i] = cells[perm[i]]."""
    def rot(p):   # 90° clockwise
        return [p[(2 - c) * 3 + r] for r in range(3) for c in range(3)]

    def flip(p):  # mirror left-right
        return [p[r * 3 + (2 - c)] for r in range(3) for c in range(3)]

    out, p = [], list(range(9))
    for _ in range(4):
        out += [p, flip(p)]
        p = rot(p)
    return out


SYMMETRIES = _symmetries()


# ---------------------------------------------------------------- cells

def parse_cells(text: str) -> list[Cell]:
    """'2,7,6/9,5,1/4,3,8' -> [2,7,6,9,5,1,4,3,8]; '_' or '' blank, '?' illegible."""
    rows = text.strip().split("/")
    if len(rows) != 3:
        raise ValueError(f"need 3 rows separated by '/': {text!r}")
    cells: list[Cell] = []
    for row in rows:
        items = row.split(",")
        if len(items) != 3:
            raise ValueError(f"need 3 cells per row separated by ',': {text!r}")
        for item in items:
            t = item.strip()
            if t in ("", "_"):
                cells.append(None)
            elif t == ILLEGIBLE:
                cells.append(ILLEGIBLE)
            elif t.lstrip("-").isdigit():
                cells.append(int(t))
            else:
                raise ValueError(f"cell must be a number, '_' or '?': {t!r} in {text!r}")
    return cells


def format_cells(cells: list[Cell]) -> str:
    tok = ["_" if c is None else str(c) for c in cells]
    return "/".join(",".join(tok[r * 3:r * 3 + 3]) for r in range(3))


def _digit(c: Cell) -> bool:
    return isinstance(c, int) and not isinstance(c, bool)


def norm(c: Cell) -> Cell:
    """For comparisons '?' counts as blank."""
    return c if _digit(c) else None


def transform(cells: list[Cell], perm: list[int]) -> list[Cell]:
    return [cells[i] for i in perm]


# ---------------------------------------------------------------- one box

def is_filled(cells: list[Cell]) -> bool:
    return any(_digit(c) for c in cells)


def n_filled(cells: list[Cell]) -> int:
    return sum(_digit(c) for c in cells)


def is_invalid(cells: list[Cell]) -> bool:
    """A repeated digit, or a digit outside 1-9."""
    d = [c for c in cells if _digit(c)]
    return any(not 1 <= c <= 9 for c in d) or len(d) != len(set(d))


def is_magic(cells: list[Cell]) -> bool:
    """Uses 1-9 exactly once and all 8 lines sum to 15."""
    if not all(_digit(c) for c in cells) or sorted(cells) != list(range(1, 10)):
        return False
    return all(sum(cells[i] for i in line) == 15 for line in LINES)


def pairs_count(cells: list[Cell]) -> int:
    """Opposite pairs (c1,c9),(c2,c8),(c3,c7),(c4,c6) both filled and summing to 10."""
    return sum(1 for a, b in OPPOSITE_PAIRS
               if _digit(cells[a]) and _digit(cells[b]) and cells[a] + cells[b] == 10)


def pairs_all_ten(cells: list[Cell]) -> bool:
    """At least one opposite pair is complete and every complete pair sums to 10."""
    done = [(a, b) for a, b in OPPOSITE_PAIRS if _digit(cells[a]) and _digit(cells[b])]
    return bool(done) and all(cells[a] + cells[b] == 10 for a, b in done)


def center_is_5(cells: list[Cell]) -> bool:
    return cells[CENTER] == 5


def corners_filled(cells: list[Cell]) -> bool:
    return all(_digit(cells[i]) for i in CORNERS)


def corners_even(cells: list[Cell]) -> bool:
    return corners_filled(cells) and all(cells[i] % 2 == 0 for i in CORNERS)


def change_count(a: list[Cell], b: list[Cell]) -> int:
    """Cells that differ; blank vs digit is different, blank vs blank the same."""
    return sum(norm(x) != norm(y) for x, y in zip(a, b))


def change_sym(a: list[Cell], b: list[Cell]) -> int:
    """change_count, minimised over the 8 rotations/reflections of the later box b."""
    return min(change_count(a, transform(b, p)) for p in SYMMETRIES)


def canonical(cells: list[Cell]) -> tuple:
    """The same key for a box and all its rotations/reflections ('?' as blank)."""
    def key(c):
        return tuple(-1 if norm(x) is None else x for x in c)
    return min(key(transform(cells, p)) for p in SYMMETRIES)


# ---------------------------------------------------------------- a sheet

@dataclass
class Box:
    box_id: int
    cells: list[Cell] = field(default_factory=lambda: [None] * 9)
    box_order: int | None = None
    order_source: str = "default"        # default | evidence
    checked_sums: int = 0
    notes: str = ""
    flag_invalid: int = 0
    flag_copy: int = 0

    @property
    def filled(self) -> bool:
        return is_filled(self.cells)


def annotate(boxes: list[Box]) -> list[Box]:
    """Fill in default box_order and the invalid/copy flags, in place.

    Default order is box_id order skipping empty boxes. A box whose order the coder
    set from visible evidence keeps it; empty boxes have no order.
    """
    filled = sorted((b for b in boxes if b.filled), key=lambda b: b.box_id)
    for rank, b in enumerate(filled, 1):
        if b.order_source != "evidence" or b.box_order is None:
            b.order_source = "default"
            b.box_order = rank
    for b in boxes:
        if not b.filled:
            b.box_order = None
            b.order_source = "default"
        b.flag_invalid = int(b.filled and is_invalid(b.cells))
        b.flag_copy = 0
    seen: list[list[Cell]] = []
    for b in sequence(boxes):
        # Same digits in the same positions; rotations/reflections don't count.
        b.flag_copy = int(b.cells in seen)
        seen.append(list(b.cells))
    return boxes


def sequence(boxes: list[Box]) -> list[Box]:
    """Filled boxes in the order they were filled (box_order, then box_id)."""
    return sorted((b for b in boxes if b.filled),
                  key=lambda b: (b.box_order if b.box_order is not None else 10**6, b.box_id))


def seed_boxes(boxes: list[Box]) -> dict[str, int | None]:
    """For the seed codes that can be read off the digits: box_order of the first box with
    5 in the center, and the first box whose opposite pairs all make 10 (at least one pair
    complete, every complete pair summing to 10). seed_pairs itself is a judgment.
    Shown to the coder as a suggestion; the codes themselves are judged (notes count too)."""
    tests = {"seed_center5": center_is_5,
             "seed_pairs": pairs_all_ten}
    return {name: next((b.box_order for b in sequence(boxes) if t(b.cells)), None)
            for name, t in tests.items()}


def order_problems(boxes: list[Box]) -> list[str]:
    """Warnings a coder should see: duplicate box_order values."""
    orders = [b.box_order for b in boxes if b.filled and b.box_order is not None]
    dupes = sorted({o for o in orders if orders.count(o) > 1})
    return [f"box_order {o} is used more than once" for o in dupes]


def _manual_could_change(cells: list[Cell]) -> bool:
    """Could reading a '?' as some digit change a result for this box?

    Tries every digit the 1-9-once rule still allows (more than 3 '?' -> yes) and
    compares filled / center-5 / pairs / solved / corner parity against '?' as blank.
    """
    qs = [i for i, c in enumerate(cells) if c == ILLEGIBLE]
    if not qs:
        return False
    if len(qs) > 3:
        return True

    def features(cs):
        return (is_filled(cs), center_is_5(cs), pairs_count(cs), is_magic(cs),
                corners_filled(cs), corners_even(cs))

    blank = [norm(c) for c in cells]
    base = features(blank)
    used = {c for c in blank if _digit(c)}
    options = [d for d in range(1, 10) if d not in used] or list(range(1, 10))
    for combo in product(options, repeat=len(qs)):
        trial = list(blank)
        for i, d in zip(qs, combo):
            trial[i] = d
        if features(trial) != base:
            return True
    return False


def student_measures(boxes: list[Box]) -> dict:
    """Section 3.3 measures for one student."""
    annotate(boxes)
    seq = sequence(boxes)
    n = len(seq)
    m: dict = {k: None for k in (
        "n_boxes", "mean_fill", "center5_rate", "pairs_max", "pairs_mean", "latency_center5",
        "change_mean", "change_sym_mean", "checked_rate", "solved_box", "latency_solved",
        "parity_rate", "flag_manual")}
    m["n_boxes"] = n
    m["solved_box"] = 0
    m["flag_manual"] = int(any(_manual_could_change(b.cells) for b in boxes))
    if n == 0:
        return m

    m["mean_fill"] = mean(n_filled(b.cells) for b in seq)
    with_c5 = [b for b in seq if _digit(b.cells[CENTER])]
    if with_c5:
        m["center5_rate"] = sum(center_is_5(b.cells) for b in with_c5) / len(with_c5)
    pairs = [pairs_count(b.cells) for b in seq]
    m["pairs_max"], m["pairs_mean"] = max(pairs), mean(pairs)
    m["latency_center5"] = next((b.box_order for b in seq if center_is_5(b.cells)), None)

    if n >= 2:
        plain, sym = [], []
        for prev, later in zip(seq, seq[1:]):
            # A copy of an earlier box changed nothing.
            plain.append(0 if later.flag_copy else change_count(prev.cells, later.cells))
            sym.append(0 if later.flag_copy else change_sym(prev.cells, later.cells))
        m["change_mean"], m["change_sym_mean"] = mean(plain), mean(sym)

    m["checked_rate"] = sum(1 for b in seq if b.checked_sums) / n
    solved = [b for b in seq if is_magic(b.cells)]
    m["solved_box"] = int(bool(solved))
    m["latency_solved"] = solved[0].box_order if solved else None
    full_corners = [b for b in seq if corners_filled(b.cells)]
    if full_corners:
        m["parity_rate"] = sum(corners_even(b.cells) for b in full_corners) / len(full_corners)
    return m


def all_measures(students: dict[str, list[Box]]) -> dict[str, dict]:
    """Every section 3.3 measure for every student. (Group sharing was dropped.)"""
    return {t: student_measures(boxes) for t, boxes in students.items()}
