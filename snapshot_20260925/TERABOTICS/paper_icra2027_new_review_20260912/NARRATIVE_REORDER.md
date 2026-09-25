# Experiment narrative reordering

Started from latest author revision `3215aff`, fetched before editing.
Author deletions of the optimality caveat and repeated example caveat were
preserved. Abstract, introduction, setup, methods, figures, conclusion,
all numerical values and source data were left unchanged.

## New reading order

1. Training and Validation Procedure: explicitly pair the interpolation
   tests to the 25 planar orientations, and force comparisons to the 25
   planar / 18 human configurations.
2. Operating Settings (author content preserved).
3. Scan Comparisons and Contact Measures: centroid notation generalised
   from GP-only to predicted centroid, covering interpolation too.
4. Contact Prediction and Scan Efficiency: localisation comparison,
   then early stopping results on both surfaces, then force ablation.
5. Correction on the Compliant Planar Surface.
6. Correction on Volunteer Skin.

Each comparison now starts with its research purpose. Native GP predictive
uncertainty motivates stopping; the two standard interpolation methods
produce point estimates without this uncertainty. No claim that all
interpolation-based stopping is impossible. Same measured prefixes are
claimed only for the two explicitly matched prefix examples; the cohort
comparison is described as matched contact configurations.

## Checks

- Manuscript compiles: 10 pages, no empty pages.
- Numeric-value sets in experiments unchanged by reordering.
- No duplicate labels, undefined references or overfull boxes.
- Only experiments and one discussion paragraph edited.
- Figure sequence now predictor comparison (Fig. 7), aggregate correction
  results (Fig. 8), human contact photographs (Fig. 9).
- Rendered pages 6--10 inspected in `reordered_pages.png`.

Pushed and verified remote main/HEAD:
`f9ed6a8c7cf030f78f5c38597ae1e5863d80eea4`. Working tree clean.
