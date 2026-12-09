### 3.6 Judged codes: seeds (worksheet pass)
A seed is a structural fact about the magic square that a student can use to place numbers. Code each of the four seeds separately, by where it FIRST shows up:

| Code | Rule |
|---|---|
| 1, 2, 3, … | The box_order of the first box where the seed shows up (the box order from the transcription, not the box's position on the page) |
| PAGE | No box has it, but it shows up elsewhere on the page: a note, scratch work, the hint card |
| NO | It shows up nowhere |
| UNK | Pages missing or unreadable |

The four seeds:
- `seed_15`: 15 as the target. 15 marked as what every line must sum to ("= 15" beside a line, line sums checked against 15). A trial line that happens to sum to 15 doesn't count.
- `seed_center5`: a 5 in the center cell (c5), in any box, including a final correct square.
- `seed_pairs`: opposite pairs that make 10. The student deliberately puts numbers that add to 10 on opposite sides of the center (c1+c9, c2+c8, c3+c7, c4+c6). One pair is enough when the box makes it clear it was on purpose, e.g. a box with only the middle row 3, 5, 7 filled, or a note that opposites add to 10. A full box where one pair happens to make 10 and the others don't is not it. A correct square counts (all four pairs make 10).
- `seed_rule`: any other written rule about where numbers go ("9 and 8 can't be in the same row"). A box number means the rule is written beside that box.

Rules: pick the first box where the seed shows up, even if it is also written somewhere else; PAGE only when no box has it. A correct square counts like any other box: if the solved box is the first (or only) box with 5 in the center or with opposite pairs making 10, the seed emerges at that box. Whether the student kept using the seed afterwards is not part of these codes (the measures center5_rate and pairs_mean show that). For seed_center5 the digits decide: read them from the transcription. seed_pairs is a judgment about whether the pairing looks deliberate.
