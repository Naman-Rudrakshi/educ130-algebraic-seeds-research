### 3.3 Computed measures (pure Python, shared by both tools)
A **filled box** has at least one digit. `?` counts as blank.

| Column | Formula |
|---|---|
| n_boxes | Number of filled boxes |
| mean_fill | Mean number of filled cells per filled box |
| center5_rate | (# filled boxes with c5 = 5) ÷ (# filled boxes with c5 filled) |
| pairs_max, pairs_mean | Per box: count of pairs (c1,c9),(c2,c8),(c3,c7),(c4,c6) both filled and summing to 10 (0–4); max and mean across filled boxes |
| latency_center5 | box_order position of the first box with c5 = 5; empty if never |
| change_mean | For consecutive filled boxes in box_order: number of cells that differ (blank vs digit = different, blank vs blank = same); mean across pairs. Empty if < 2 filled boxes |
| change_sym_mean | Same, but each comparison takes the minimum over the 8 rotations/reflections of the later box |
| checked_rate | Boxes with checked_sums = 1 ÷ filled boxes |
| solved_box | 1 if any box uses 1–9 exactly once and all 8 lines sum to 15 |
| latency_solved | box_order of the first correct box |
| parity_rate | Boxes with even digits in all 4 corners ÷ boxes with all 4 corners filled |
| flag_manual | 1 if a `?` could change a result (e.g., the center of an otherwise correct square) |

Invalid boxes count toward everything except solved_box. Copies count toward n_boxes, and their change score is 0.
