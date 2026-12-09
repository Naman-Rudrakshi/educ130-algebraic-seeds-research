# Magic squares coding tools (periods 5 and 6)

Two coders, one schema: **Tool 1** (`manual_app.py`) is how you code by hand;
**Tool 2** (`auto_coder.py`) writes the same records and CSVs with `coder = auto`;
`compare.py` computes agreement between them.

## Files

| File | What it is |
|---|---|
| `period5_students.csv` | The file mapping: one row per student (tracking, group, front/back photo, `id_status`, note). **Edit this to fix IDs or groups.** Rows marked `needs_check` still need your roster. |
| `codebook.py` | Every code value, field, help text and output column. Both tools read it. Bump `CODEBOOK_VERSION` when you change the codebook. |
| `measures.py` | The section 3.3 computed measures, in pure Python. Both tools import it. |
| `store.py` | Saving records, computing measures across students, CSV export, page images. |
| `manual_app.py` + `static/` | Tool 1. |
| `auto_coder.py` | Tool 2 (calls the Claude API). |
| `page_prep.py` | Tool 2 step 1: header blanking, deskew, grid crops (no API). |
| `auto_config.json` | Tool 2 model, effort, image sizes, which prompt files each stage uses, pilot students. |
| `prompts/` | Tool 2 prompts: three task files plus the codebook sections, copied verbatim from the brief. |
| `compare.py` | Human vs auto agreement. |
| `tests/` | Unit tests (measures, kappa, schemas, and an end-to-end Tool 2 run with a fake API). |
| `config.json` | Where the raw photos, mapping and data live. |

Coding data lives in `../coding_data/`:
`human/<tracking>.json` (one record per student, saved as you type), `human/_history.jsonl`
(every save ever made, as a safety net), `auto/` (same for Tool 2), `auto_runs/` (Tool 2
crops, raw responses, cache, log), `images/` (page images cache) and `output/` (CSVs,
review page, comparison).

## Period 6

Every tool takes `--period 6`. Period 6 data lives in `../coding_data_p6/` (same layout as
`coding_data/`), and the students come from `sorter/period6_pages.csv` (one row per photo;
fix assignments there, or with `python3 sorter/review_period6.py`).

```
python3 coding/manual_app.py --period 6          # http://127.0.0.1:5006 (period 5 stays on 5005)
python3 coding/auto_coder.py --period 6 --pilot  # pilot students 16, 9, 3
python3 coding/compare.py --period 6
```

What is different from period 5:
* **No warm-up; a hint pass instead.** Some students used a hint card (12 of 23). It comes
  in two versions: A asks to calculate 1+2+…+9, B asks 1+9+2+8+3+7+4+6+5. The hint pass
  codes `hint_version`, `hint_used` and `hint_helped` (the two tick boxes), `hint_calc`
  (warm-up categories, for the card's sum), `hint_correct` and `hint_notes`. Every hint
  code is blank for a student with no card; `hint_card` (1/0) comes from the mapping.
* **Worksheet pass photos:** the end-of-period front (the boxes are transcribed from it),
  the mid-period front(s), the hint card and its back, and the back of the worksheet
  (reflection). Work on the hint card counts as worksheet evidence (45 ÷ 3 = 15 on the
  card, with no box marked with 15, → seed_15 = page only). The written reflection answers and the flowchart are not evidence (as in
  period 5); scrap arithmetic on the back is.
* **filled_at_mid** per box (1 / 0 / ? / blank = no mid photo): did the box already have
  digits in the mid-period photo? `n_boxes_mid` counts the 1s. In Tool 1 it is the small
  "mid" menu on each box.
* **Photos are turned upright automatically** (from the reading direction of the printed
  text). If one is still sideways, press **⟳ Turn page** in Tool 1; that is saved for good
  (`images/rotation_manual.json`) and Tool 2 uses it too.
* **Privacy for mid-period photos:** they show the desk, often with other students' papers,
  so every "Tracking Number", "Group Number" and "Name" label anywhere in the photo is
  whited out with the room around it, and the photo is cropped to the grids when all 12
  are found. A photo with no label found is not sent (flagged). On the hint card only the
  label is whited out, so the version letter and tick boxes stay visible.
* Student 7 has no end-of-period photo: the boxes come from the mid-period photo.
  Students 12_A and 12_B both wrote 12 (see the mapping notes).

## Run Tool 1

```
python3 coding/manual_app.py
```
It opens http://127.0.0.1:5005 (local only). Needs Flask, which is already installed.
`?student=14&pass=warmup` in the URL opens a specific student and pass.

* **Worksheet pass** shows the front page only: transcribe the boxes, then code magic sum
  method and the four seed codes (where each seed first shows up: a box, page only, or not seen; the digits' own answer is shown beside the dropdown). Computed measures update as you type.
* **Warm-up pass** shows the front and the back (warm-up work is mostly in the Q5 area of
  the back, and some students did sums on the front). Box editor and measures are hidden.
* To keep the two passes apart (codebook rule 7), do the worksheet pass for every student
  first, then the warm-up pass for every student, rather than both for one student.

Box editor keys: type a digit and it moves to the next cell (then on to the next box);
`_`, `-` or space = blank; `?` = illegible; Backspace clears or goes back; arrows move;
double-click a cell to type a value like 10. Type a box_order only when there is visible
evidence; leave it empty for the default (shown in grey). Flags (invalid, copy) appear on
their own.

Student keys: Alt+← / Alt+→ for previous/next student; F fits the page; scroll to zoom,
drag to pan, double-click to zoom in.

Saving is automatic. If the app is closed mid-edit, the browser keeps the change and
restores it next time. **Mark done** is per pass. **Export CSVs** writes
`coding_data/output/boxes_human.csv` and `students_human.csv`.

## Run Tool 2 (automated coder)

```
python3 coding/auto_coder.py --pilot    # the pilot students in auto_config.json (8, 14, 24)
open coding_data/output/auto_review.html
```
By default (`"backend": "claude_code"`) every request goes through headless Claude Code
(`claude -p`), so it runs on your Claude plan at no extra cost and counts toward the
plan's usage limits. It uses the newest Claude Code on the machine (the copy inside the VS
Code extension; the standalone `claude` on the PATH is too old for this model), and
ignores `ANTHROPIC_API_KEY` so it can never bill the API. If a usage limit is reached, the
run stops; finished calls are cached, so run the same command again after the reset.
`--backend api` uses the paid Claude API with `ANTHROPIC_API_KEY` instead.
Other options: `--students 8,14`, no option = all 22, `--repeat 2` (second run for
self-consistency → `output/self_consistency.csv`), `--force` (ignore the cache),
`--dry-run` (prepare pages and write the exact requests to `auto_runs/dry_run/`, no API).

Per student it makes three calls, each validated against a schema built from `codebook.py`:
1. **Transcribe:** the full front page plus the 12 grid crops → cells, per-cell confidence,
   checked_sums, order evidence, notes, and student-drawn grids (13+).
2. **Worksheet pass:** the front page, the transcription and the computed measures →
   the four seed codes, with evidence. No warm-up material.
3. **Warm-up pass:** back and front pages → warm-up codes with evidence. No boxes,
   measures or worksheet codes.

What it does to keep the work reproducible and safe:
* **Privacy:** the header strip (tracking, group, names) is painted white on every image before
  anything is sent. Group numbers come from `period5_students.csv`. Check the pages in
  `auto_runs/pages/` if you want to see exactly what leaves your laptop.
* **Pages:** scikit-image finds the 12 printed grids (all 22 fronts: 12/12) and levels
  the page; crops keep a margin so sums written beside a box are included. If a page ever
  fails, it is flagged and the model reads the boxes from the full page.
* **Settings and outputs:** the model and settings live in `auto_config.json`, the prompts
  in `prompts/`. Every raw response is saved in `auto_runs/raw/`. `students_auto.csv` records
  `codebook_version`, `model` (the model that actually answered) and `prompt_hash`.
* **Cache:** reruns with the same images, prompts and settings come from `auto_runs/cache/`
  and are not billed again. Change a prompt and only the affected calls rerun.
* **Failures:** an invalid response is retried once. If it fails again, that pass's codes
  become UNK, the box notes say AUTO TRANSCRIPTION FAILED, and the failure is logged in
  `auto_runs/log.jsonl`.
* **Low confidence:** cells read with confidence below 0.6 are listed in the box's notes and
  shown in yellow on the review page.
* **Model:** `claude-opus-5-5`, effort `high`, in both backends. Through Claude Code, the
  prompt files replace Claude Code's own system prompt, and all tools are turned off, so
  the model only sees the prompt and the images. `max_tokens` and `"fallbacks"` apply only
  to `--backend api`. There, `"fallbacks": "default"` lets the API retry on another model
  if this one declines; the `model` column shows when that happened.

## Compare (after both coders are done)

Press **Export CSVs** in Tool 1, then:
```
python3 coding/compare.py
```
Results go to `coding_data/output/compare/`:
* `report.md`: the summary table.
* `cells_by_student.csv` and `cell_disagreements.csv`: transcription agreement, each
  disagreeing cell listed with its crop.
* `code_agreement.csv`: kappa and percent agreement per code, plus, for the seed codes,
  agreement on the kind of answer (a box / page only / not seen).
* `confusion_<code>.csv`: one confusion matrix per code.
* `disagreements.csv`: student, code, human value, auto value and auto evidence, for you to
  resolve.

A student counts for a pass once you have coded it in Tool 1. compare.py only reads the
coders' files.

## Tests

```
python3 -m pytest coding/tests
```

## Decisions and interpretations (check these)

* Grids drawn on the back page are **not** boxes (front page only).
* The warm-up pass shows both pages; the worksheet pass shows the front only.
* `pair_evidence` is derived automatically from wu_q1/wu_q2 by the codebook rule.
* `UNK` was added to the 0/1 warm-up fields (codebook rule 3).
* **Warm-up Q3 and Q4 are not coded** (your call, codebook 1.1): wu_q3_parity, wu_q4_pairs,
  wu_q4_45, wu_q4_parity and wu_q4_text were removed from the codebook, the CSVs and the
  prompts. Q3/Q4 work still
  counts toward wu_present.
* Codebook 1.1 adds the period 6 hint pass and filled_at_mid. `codebook_p6_hint.md` and the
  `*_p6.md` task prompts were written for period 6; they are not from the original brief.
* **Group work is not analysed** (your call): `n_shared_boxes`, `first_shared_order` and the
  strategy edge case about squares shared with groupmates were removed from the code and
  from the prompts. `group` stays as a plain column taken from the mapping.
* `flag_manual`: 1 if reading any `?` as a digit the 1–9-once rule still allows would
  change whether a box is filled, has 5 in the center, its pair count, whether it is
  solved, or its corner parity.
* Rotations/reflections: `flag_copy` ignores them (exact copies only); `change_sym_mean`
  includes them.
* Tool 2 gives evidence for every code. Codes without an evidence column in the schema
  (the seed codes, the 0/1 warm-up codes) keep their evidence in `auto/<tracking>.json`
  (`auto_evidence`). compare.py and the review page show it.
* The warm-up prompt tells the model to ignore the reflection content (the flowchart and the
  answers to the printed questions) but to count warm-up arithmetic wherever it appears.
* Added columns `model` and `prompt_hash` at the end of `students_*.csv` (blank for human).

## Codebook 1.2: seeds instead of strategy type

`strategy_type` (BRUTE/PARTIAL/STRUCT/INSUFF) and `latency_15` are gone. In their place, four
codes, one per seed, each saying where the seed first shows up: `box N` (box_order), `page
only`, `not seen` or `can't tell`. The seeds: `seed_15` (15 as the target), `seed_center5`,
`seed_pairs` (opposite numbers placed to make 10; one deliberate pair is enough), `seed_rule` (any other written placement rule). `n_seeds` and `first_seed_box` are derived.
Records coded under 1.1 keep their old `strategy_type` and `latency_15` in the JSON file,
untouched; they are no longer shown or exported.

Codebook 1.3 removed `rows_of_15_evidence` from the warm-up pass and the evens-in-corners
seed (`seed_evens`). The computed measure `parity_rate` (evens in all four corners) stays.

`magic_sum_method` (and `ms_evidence`) was removed as too ambiguous; `seed_15` records where
15 as the target first shows up. `prompts/codebook_3_5_magic_sum.md` is no longer used.

## Boxes from your coding (`--boxes human`, the period 5 default)

The automatic coder no longer reads the grids itself when you have finished a student's
worksheet pass: it copies your boxes (digits, box order, sums ticks, notes) and sends them as
the ground truth, so the model only does the coding (seeds, warm-up). Students whose
worksheet pass isn't marked done are skipped. `--boxes model` brings back the transcription
step (period 6 uses it by default until its boxes are coded by hand; set `"boxes"` in the
`period6` block of auto_config.json to change that). compare.py leaves copied boxes out of
the transcription agreement, since they agree by construction.

**No warm-up rule (applied on export, both coders):** when `wu_present` is 0, `wu_q1` and
`wu_q2` are written as NONE and `wu_correct_q1` / `wu_correct_q2` as blank. Saved codes are
not changed; only the CSVs are.
