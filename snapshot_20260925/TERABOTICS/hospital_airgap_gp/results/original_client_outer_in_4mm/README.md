# Original Client: Full 22-Line vs Outer-In 4 mm

## One-Minute Conclusion

The no-surface 4 mm outer-in replay reduces mean geometric stage travel from
`494.4 mm` to
`163.0 mm` (`67.0%`),
but its mean 3 mm-spot coverage is only `77.7%`. On the primary
manual-only subset, binary accuracy changes by only `+1.3%`
while localized 3x3 position accuracy changes by `-23.1%`
(`42.3%` to
`19.2%`). It is therefore not a
validated replacement for the full 22-line route when an accurate correction
point is required.

The patient-level paired bootstrap interval is
`[+0.0%, +3.9%]`
for the binary-accuracy change and
`[-41.7%, -8.0%]`
for the localized-position change. The binary improvement is not robust,
whereas the position loss remains below zero across the interval.

The original rule itself is the main limitation: both routes achieve
`100%` manual gap recall, but good-contact specificity is only
`6.1%` for full 22-line and
`8.2%` for outer-in. In this rule, even one
air-like point can produce a centroid, causing many false robot triggers.

## Does Outer-In Need a 2D Surface?

No, not during real acquisition. The original client classifies each waveform
independently, then clusters only the measured air-like points. A physically
acquired outer-in scan can therefore operate directly on its waveform stream.

For this retrospective hospital test, outer-in waveforms do not exist. This
experiment avoids a reconstructed surface by snapping each planned route
sample to the nearest real point from the dense 22-line raster, accepting only
matches within the `1.5 mm` spot radius. Mean snap distance is
`0.250 mm`; the worst is
`1.457 mm`. This is less assumption-heavy
than interpolation, but it remains a route replay and must not be presented as
a physically acquired outer-in validation. Only
`9` of
`71363` planned route samples
(`0.013%`) were outside the matching
radius, across `2` scans.

## Dataset

- Full control/ROI maps available: `140`
- Unique 22-line acquisitions analysed: `133`
- Exact duplicate acquisitions removed: `5`
- Non-22-line scans excluded: `2`
- Point-only records without scan waveforms excluded: `11`
- Manual-only primary subset: `79`
- All valid-label secondary subset: `120`
- Excised ROI scans: `0`

All point decisions use the original client threshold `-1.5` and the shared
T076 calibration reference used in the preceding hospital comparison.

## Manual-Only Accuracy

| Route | n | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | Localized gap cell |
|---|---:|---:|---:|---:|---:|---:|---:|
| `full_22_line` | 79 | 41.8% | 53.1% | 100.0% | 6.1% | 17.7% | 42.3% |
| `outer_in_4mm` | 79 | 43.0% | 54.1% | 100.0% | 8.2% | 11.4% | 19.2% |

Confusion counts for full 22-line are TP/TN/FP/FN =
`30/3/`
`46/0`. For outer-in
they are `30/4/`
`45/0`.

## All Valid Labels (Secondary)

This subset includes accepted pseudo labels and is not independent manual
ground truth.

| Route | n | Binary accuracy | Balanced accuracy | Gap recall | Good specificity | Exact 11-class | Localized gap cell |
|---|---:|---:|---:|---:|---:|---:|---:|
| `full_22_line` | 120 | 48.3% | 62.7% | 100.0% | 25.3% | 31.7% | 51.5% |
| `outer_in_4mm` | 120 | 50.8% | 64.5% | 100.0% | 28.9% | 25.0% | 18.2% |

## Route Fidelity

- Outer-in mean distance fraction of full 22-line: `33.0%`
- Outer-in mean 3 mm-spot coverage: `77.7%`
- Mean selected real-waveform fraction: `14.7%`
- Planned samples outside the 1.5 mm matching radius: `9/71363`
- Worst full-raster distance to the outer route: `2.87 mm`
- Binary output agreement with full 22-line: `97.7%`
- Exact centroid-derived grid agreement: `54.1%`
- Median centroid displacement: `3.89 mm`
- 95th-percentile centroid displacement: `11.38 mm`

The outer route usually preserves the overly sensitive gap/no-gap trigger, but
does not preserve the correction location reliably.

## Accuracy Definitions

- Binary truth: accepted label is `good_contact` versus any gap label.
- Predicted gap: the unmodified original client returns any centroid.
- Exact 11-class: `good_contact`, `global_gap`, or one of nine 3x3 cells.
- Localized gap cell: exact 3x3 match among non-global manually labelled gaps.
- The original client cannot output `global_gap`; global labels contribute only
  to binary detection and count as incorrect for exact 11-class accuracy.
- Confidence intervals in `accuracy_summary.csv` use patient-level bootstrap.

The manual label is scan-level, not a registered pixel mask or exact centroid.
Distance reduction is geometric and is not measured stage wall-clock time.

## Outputs

- `route_accuracy_overview.png`: aggregate comparison
- `figures/<date>/<patient>/`: per-scan full versus outer-in plots
- `route_replays/`: route points, selected measured indices, and centroids
- `per_scan_results.csv`: all route, prediction, and label results
- `accuracy_summary.csv`: point estimates and patient-bootstrap intervals
- `paired_accuracy_difference.csv`: outer-minus-full paired differences
- `route_geometry_summary.csv`: distance, coverage, and replay fidelity
- `excluded_records.csv`: point-only, non-22-line, and duplicate exclusions
