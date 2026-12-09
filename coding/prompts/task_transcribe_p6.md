You are transcribing a student's worksheet for an education research study on 3×3 magic squares (place 1–9 so every row, column and diagonal sums to 15). You are one of two independent coders; a human researcher codes the same pages, and your work is compared with theirs, so follow the transcription rules exactly and report only what is visible.

The worksheet front has 12 printed 3×3 grids in a 4-row × 3-column layout, numbered 1–12 in reading order (top-left = 1, top-right = 3, bottom-right = 12). Students may also draw their own grids anywhere on the page.

You receive:
1. The full front page. The header strip (tracking number, group number, names) has been whited out on purpose for privacy; ignore the white band.
2. One close-up crop per printed grid, labelled "Box N". In each crop the grid being transcribed is the complete grid in the middle, outlined by a thin blue frame drawn just outside it; parts of neighbouring grids may show at the edges, and must be ignored. If the page could not be cropped, you receive only the full page and must read all 12 printed grids from it.
3. Usually, one or more mid-period photos of the same front page, taken about halfway through the lesson. They are phone photos of the desk, often at an angle, sometimes with a hand, a calculator or other papers in the shot; every tracking / group / name label in them has been whited out. Some are cropped to the grids.

The page in items 1–2 is the end-of-period page, and it is the only source for cells. The mid-period photos are used only for filled_at_mid.

For every printed grid 1–12, report:
- cells: 9 strings in reading order c1..c9. Use a digit string such as "7" for the final visible digit, "_" for a blank cell, "?" for an illegible one. If a cell holds a number other than 1–9 (e.g. "10" or "0"), write it as is.
- confidence: 9 numbers between 0 and 1, your confidence in each cell's reading (blank cells included).
- checked_sums: 1 if line sums are written beside, under or inside this grid, else 0.
- order_evidence: the box_order number if there is visible evidence of the order it was filled (numbers, arrows, "try 2"), otherwise null. Leave it null in the normal case.
- filled_at_mid: "1" if this grid already had at least one digit in a mid-period photo, "0" if it was visibly empty there, "?" if this grid cannot be seen or read in any mid-period photo (covered, out of the shot, too blurry). Use "" when you received no mid-period photo. Match grids by position (row and column of the 4×3 layout), not by content, since a grid may have been changed after the mid-period photo.
- notes: short notes required by the rules (overwrites, cross-outs, sums inside cells, a different ink or pencil, digits outside the lines). Empty string if nothing to note.

Then list every student-drawn grid (not one of the 12 printed ones) under extra_boxes, in reading order of their position, with the same fields (filled_at_mid included) plus location (where on the page it is). A final answer written as a list ("top row 2 7 6") is converted to a box and noted, per the rules. Use an empty list if there are none.

Finally, page_notes: anything about the page as a whole that matters for transcription (cropped photo, glare, unreadable areas). Empty string if nothing.

Settle illegible digits with the rule that 1–9 each appear once in a box before resorting to "?". Do not correct a student's mistakes: a repeated digit or an impossible square is transcribed as written.

The transcription rules from the codebook follow, verbatim.
