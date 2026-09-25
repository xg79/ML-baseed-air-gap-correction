# Supplementary comparisons, 12 September 2026

Latest Overleaf revision fetched and fast-forwarded: `b561739`.
The completed manuscript changes compiled successfully and were committed
as `2a95175` (Add spatial prediction and force prior comparisons).
Push succeeded; remote HEAD and main were verified as
`2a9517513efcea0c29ac10c4ee16badb73f7e171`. Working tree is clean.
Author root.tex, abstract, and updated setup image are unchanged.

Author-provided summaries are stored by `build_comparison.py` in
`comparison_data.json`; these are not newly verified raw measurements.
Complete-case statistics are in `comparison_metrics.json`.
`root.pdf` compiles successfully (10 pages); `predictor_comparison.png`
previews the new vector figure in the manuscript.

## Author clarification received

1. Planar linear interpolation: 2.3 mm appended as the 17th offset.
   Complete mean/SD: 2.2412 / 1.0314 mm.
2. Human force-off: 1.3 mm appended as volunteer 3's fourth offset.
   Complete 11-contact mean/SD: 1.4364 / 0.8028 mm.

Both complete results are included in the manuscript. The <5% criterion
is described as an empirical operating choice for the current ~3-mm spot
setup, permitting progression to skin measurements. Spot size alone does
not establish that residual gaps have negligible effects on tissue spectra;
no such signal-quality result is claimed.

## Comparison scope

- Full-route interpolation versus deployed GP is a procedure comparison,
  not equal acquisition budgets. Two additional prefix examples hold the
  observations and travel fixed.
- Interpolation was not assigned a stopping policy; do not claim that
  interpolation fundamentally cannot stop early.
- Square scan is a 75-mm fixed route timing comparator. No square scan
  centroid offsets were supplied, so do not claim inferior square accuracy.
- No interpolation-based correction results were supplied.
- Retain <5% as the explicitly author-defined operating contact criterion.
- Existing sparse time conversion is estimated from 52 mm = 33 s;
  dense 252.9 s is the author-reported measured mean.
- Force-off planar all-contact mean travel: (763 + 13*80)/25 = 72.12 mm.
  Enabled 67 mm saves 7.099% relative to force-off. Human force-off mean
  travel cannot be computed from counts alone and is not reported.
