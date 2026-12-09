### 3.2 Layer 1: box transcription (one row per student per box)
Cells numbered in reading order:
```
c1 c2 c3
c4 c5 c6
c7 c8 c9
```
Format: `2,7,6/9,5,1/4,3,8`; `_` = blank, `?` = illegible.

| Column | Values | Rule |
|---|---|---|
| tracking | text | Student ID |
| group | text / blank | Group number from the header; blank if missing |
| box_id | 1–12, then 13+ | Printed grids in reading order (top-left 1 … bottom-right 12). Student-drawn grids 13, 14… in reading order of their position |
| box_order | 1, 2, 3… | Order filled. Default = box_id order skipping empty boxes; change only with visible evidence (numbers, arrows, "try 2") |
| order_source | default / evidence | |
| cells | format above | Final visible digit per cell |
| checked_sums | 0/1 | Line sums written beside, under or inside this box |
| flag_invalid | 0/1 | A repeated digit, or a digit outside 1–9 |
| flag_copy | 0/1 | Identical to an earlier box on the same sheet (same digits, same positions; rotations/reflections do NOT count) |
| notes | text | |

Edge cases: overwritten cell → the digit on top if clear, else `?`. Digits slightly outside grid lines but clearly meant for a cell → that cell. Small sums written inside a cell → ignore for `cells`, set checked_sums = 1. A box with only crossed-out content → all blanks, not filled. A grid drawn elsewhere (back of page) → box 13+, note location. A final answer written as a list ("top row 2 7 6") → convert to a box and note it. Different ink or pencil within a page → describe it in notes (it may hint at individual vs group work).
