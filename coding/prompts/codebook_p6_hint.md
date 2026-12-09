### Hint card (period 6). Written for period 6; not part of the original codebook.
The hint card has two tick boxes, "Please shade this box if you looked at this hint" and "Please shade this box if this hint helped you with your solution to the Magic Squares problem", and a sum to calculate. It comes in two versions, printed at the top right: Version A asks "Calculate: 1 + 2 + 3 + 4 + 5 + 6 + 7 + 8 + 9" (like warm-up Q1); Version B asks "Calculate: 1 + 9 + 2 + 8 + 3 + 7 + 4 + 6 + 5" (like warm-up Q2, already in pairs).

| Code | Meaning |
|---|---|
| hint_version | A / B / UNK (printed at the top right) |
| hint_used | 1 if the "looked at this hint" box is shaded, ticked or crossed; 0 if empty; UNK if not visible |
| hint_helped | 1 if the "this hint helped you" box is shaded, ticked or crossed; 0 if empty; UNK if not visible |
| hint_calc | how the Calculate sum was worked, in the warm-up categories below |
| hint_correct | 1 if the answer is 45, 0 otherwise, blank if no answer |

hint_calc categories:

| Code | Evidence |
|---|---|
| PAIR | Arrows, brackets or circles joining numbers that sum to 10; sub-totals of 10 ("10+10+10+10+5"); a note like "they all make 10" |
| SEQ | Running totals, left-to-right adding, column addition, no grouping into 10s |
| OTHER | Grouping not by 10s (e.g., 1+2+3, 4+5+6, 7+8+9) or n(n+1)/2 |
| ANS | Answer with no work |
| NONE | Visible and blank |
| UNK | Missing or unreadable |

Edge cases: both PAIR and SEQ visible → PAIR, note the switch. Checkmarks that don't join numbers into 10s are not PAIR.
