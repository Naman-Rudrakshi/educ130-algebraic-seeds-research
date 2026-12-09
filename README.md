# Algebraic seeds in a magic-square lesson

Code and de-identified data for a small classroom study (EDUC 130, CalTeach, UC Berkeley).
Two 9th-grade Algebra 1 periods solved the 3×3 magic square on a worksheet with twelve blank
grids. The study asks whether students who were shown a structural "seed" (a warm-up in
period 5, a hint card in period 6) used it in their own attempts and went on to solve.

Each student's worksheet was coded box by box. For each of four seeds, the coding records the
box where it first appeared, if it appeared anywhere:
- the magic sum 15;
- 5 in the center;
- opposite pairs that sum to 10;
- a general rule.

The coding was done twice, by hand and by an automated coder (Claude, reading the page photos
under the same codebook), and the two were compared.

## What's here

| Path | Contents |
|---|---|
| `analysis/period5.ipynb` | Period 5: human vs automated coding, seeds by box, warm-up groups. |
| `analysis/seed_ladder.ipynb` | Both periods pooled: exposed → activated → seed present, and whether students solved. |
| `coding_data/output/` | Period 5 CSVs: `students_*.csv` (one row per student), `boxes_*.csv` (one row per filled grid), `compare/` (agreement, confusion tables, disagreements). `human` is the hand coding, `auto` is the automated coder. |
| `coding_data_p6/output/` | Period 6 CSVs (automated coder only), including whether each seed first appeared before or after students moved into groups. |
| `coding/` | The codebook (`codebook.py`), computed measures, the hand-coding app, the automated coder and its prompts, the agreement script and tests. See `coding/README.md`. |
| `sorter/` | Scripts used to sort the raw classroom photos into students (OCR of tracking numbers plus a small digit classifier). |

Student IDs are `P5-01`…`P5-22` and `P6-01`…`P6-23`. The column is still named `tracking` in
the CSVs.

## De-identification

- Each student's paper tracking number was replaced with a random ID. The key is kept
  privately and is not in this repository.
- Group (table) numbers and photo file names were removed from the CSVs.
- No images of student work are included. The name and header area of each page was
  blanked before any page was sent to the automated coder.
- Not included:
  - photos or page images of student work;
  - the photo-to-student mapping files;
  - per-box crops;
  - model run logs and cached responses;
  - the trained digit-classifier weights.

Because the mapping files, images and API runs are not included, the apps, the sorter and
some tests won't run from this repository as is. The notebooks do: they read only the CSVs in
`coding_data*/output/`.

## Running the notebooks

```
pip install pandas numpy matplotlib scipy jupyter
jupyter notebook analysis/
```
