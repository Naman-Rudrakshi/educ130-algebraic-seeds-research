### 3.4 Judged code: warm-up completion (warm-up pass)
Code each item: wu_q1, wu_q2.

| Code | Evidence |
|---|---|
| PAIR | Arrows, brackets or circles joining numbers that sum to 10; sub-totals of 10 ("10+10+10+10+5"); a note like "they all make 10" |
| REUSE | (Q2 only) 45 linked to Q1: "same as #1", an arrow or = to Q1, or 45 with no work right after Q1 was worked |
| SEQ | Running totals, left-to-right adding, column addition, no grouping into 10s |
| OTHER | Grouping not by 10s (e.g., 1+2+3, 4+5+6, 7+8+9) or n(n+1)/2 |
| ANS | Answer with no work |
| NONE | Visible and blank |
| UNK | Missing or unreadable |

Also record:
- `wu_correct_q1`, `wu_correct_q2`: 1 if the answer is 45, 0 otherwise, blank if none.
- `pair_evidence`: 1 if Q1 or Q2 is PAIR; 0 if attempted and neither is PAIR; blank if neither was attempted.
- `wu_present`: 1 if any warm-up work is visible, else 0.

Edge cases: both PAIR and SEQ visible → PAIR, note the switch. REUSE with a wrong or different number → still REUSE (correctness is recorded separately). Checkmarks that don't join numbers into 10s are not PAIR. Pairing visible in Q1 (e.g., the student pairs 1+9, 2+8 from the in-order list) → PAIR, note it (strong evidence).
