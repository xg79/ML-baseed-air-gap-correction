# Hospital Route Time-Accuracy Trade-off

## Result At A Glance

- The experiment replayed 127 `control/ROI` scans from 64 patients;
  `excised=0` and failures `=0`.
- A new direct baseline makes a direction decision from traversed THz severity
  samples only. It does not construct or consult a 2D map.
- The new continuous hybrid route scans the perimeter first and then enters a
  non-jumping interior zigzag. It provides nominal full 3 mm spot coverage in
  `258.0 mm`, about `9.6%` shorter than the `285.4 mm` 12-pass zigzag.
- At 200 mm, spiral GP has the highest balanced operational accuracy (`0.882`),
  while direct evidence is better than GP on the 12-pass zigzag (`0.858`
  versus `0.835`). Confidence intervals overlap, so no universal route/model
  winner is established.
- A strict spiral-GP positive-stop policy selects `255.4 mm` on average, saves
  `31.7 mm` (`11.0%`) of its route, and matches the full-spiral balanced point
  estimate (`0.906`). This remains retrospective pseudo-reference performance,
  not robot-control accuracy.
- Spatial correlation is strong below the 3 mm spot scale but nearly absent at
  `7-10 mm`. GP is defensible for local interpolation, not for guessing an
  isolated unseen gap elsewhere in the field.

The immediate research output is a time-versus-accuracy analysis and a
prospective data protocol. The current policy must not control a robot.

## Scope And Reference

The route values are retrospectively sampled from a surface interpolated from
each complete hospital raster. Hospital spiral and hybrid trajectories were
not physically acquired. The analysis includes:

```text
127 scans, 64 patients
control: 64
ROI:     63
excised: 0
```

The complete `combined_severity` field is converted to a reference direction
with a fixed threshold of `2.0`. This creates 84 reference-action scans and 43
reference-no-action scans:

```text
action:    left, right, top, bottom, global
no action: good_contact, unclear_center
```

This is a consistent algorithmic pseudo-reference. It is not a manual visual
gap mask, a correctable-versus-non-correctable label, or a successful robot
action outcome.

## Methods Compared

### Direct measured-point baseline

The hospital `direct` method uses only severity values already encountered on
the continuous route. It computes:

- measured points above the fixed severity threshold;
- a severity-weighted centroid of those traversed points;
- direction from that centroid;
- the top-five mean measured severity for stopping confirmation.

It creates no complete field map and has no posterior uncertainty. Its gap
fraction is a path-sample fraction, not a reconstructed area measurement.

### Gaussian Process

GP receives up to 192 points from the same route prefix and reconstructs the
severity field with the configured Matérn-5/2 covariance. A direction is then
derived from the reconstructed field. The comparison therefore asks whether
spatial inference adds value beyond evidence the sensor has already measured.

### Continuous routes

| Route | Mean full distance | Mean pitch | Nominal 3 mm spot coverage | Design |
|---|---:|---:|---:|---|
| `zigzag_12` | 285.4 mm | 1.93 mm | 100.0% | Full-coverage baseline |
| `spiral_overlap` | 287.1 mm | 1.93 mm | 100.0% | Outer-in, matched overlap |
| `hybrid_perimeter_zigzag` | 258.0 mm | 2.66 mm | 100.0% | Perimeter, then interior zigzag |
| `zigzag_8` | 197.3 mm | 3.03 mm | 97.7% | Aggressive route |
| `spiral_3mm` | 200.9 mm | 3.00 mm | 98.8% | Aggressive outer-in route |

The hybrid is shorter because its interior pitch is allowed to approach the
3 mm spot diameter. It does not preserve the denser 1.93 mm overlap of the
primary routes.

## Accuracy Definition

An overall direction agreement alone can hide class imbalance. The primary
summary is therefore:

```text
balanced operational accuracy = mean(
    exact action-direction rate among reference-action scans,
    no-action specificity among reference-no-action scans
)
```

The two components, action-detection sensitivity, false-action rate, and
wrong-direction rate are retained separately. Confidence intervals use 2,000
bootstrap replicates with patient as the resampling unit, so control and ROI
scans from one patient remain together.

## Fixed 200 mm Comparison

| Route | Method | Exact action direction | No-action specificity | Balanced accuracy (95% CI) | Overall exact | Field RMSE |
|---|---|---:|---:|---:|---:|---:|
| Spiral overlap | GP | 85.7% | 90.7% | **88.2% (82.4-93.1%)** | 85.8% | 0.253 |
| Zigzag 12 | Direct | 81.0% | 90.7% | **85.8% (79.1-91.7%)** | 83.5% | n/a |
| Hybrid | Direct | 76.8% | 90.7% | 83.8% (77.0-90.0%) | 80.0% | n/a |
| Zigzag 12 | GP | 78.6% | 88.4% | 83.5% (76.8-90.5%) | 81.1% | 0.277 |
| Hybrid | GP | 75.6% | 90.7% | 83.2% (76.8-89.4%) | 79.2% | **0.230** |
| Spiral overlap | Direct | 76.2% | 88.4% | 82.3% (75.6-88.5%) | 78.7% | n/a |

The 200 mm hybrid rows contain 125 scans because two hybrid routes finish
before that checkpoint. All other displayed rows contain 127 scans.

GP helps the spiral decision at this checkpoint, but it hurts the zigzag
decision relative to direct observations. Hybrid GP has the lowest field RMSE
without having the best action decision. Field reconstruction and robot action
accuracy are different objectives.

Patient-paired bootstrap contrasts sharpen that interpretation:

- on the same spiral route at 200 mm, GP improves balanced accuracy over direct
  by `5.9 percentage points` (95% CI `0.5 to 11.7`);
- spiral GP exceeds zigzag GP by `4.7 points`, but its CI crosses zero
  (`-1.5 to 10.9`);
- at full zigzag, GP reduces exact action-direction accuracy versus direct by
  `10.7 points` (95% CI `-20.6 to -1.3`).

These are exploratory contrasts without multiplicity correction. The first
result supports a route-specific GP benefit, not a general GP claim.

## Complete Route Comparison

| Route | Method | Distance | Exact action direction | No-action specificity | Balanced accuracy (95% CI) |
|---|---|---:|---:|---:|---:|
| Zigzag 12 | Direct | 285.4 mm | 91.7% | 93.0% | **92.3% (86.8-97.1%)** |
| Spiral overlap | Direct | 287.1 mm | 88.1% | 93.0% | 90.6% (84.8-95.8%) |
| Spiral overlap | GP | 287.1 mm | 88.1% | 93.0% | 90.6% (84.8-95.8%) |
| Zigzag 12 | GP | 285.4 mm | 81.0% | 95.3% | 88.2% (82.5-93.4%) |
| Hybrid | Direct | 258.0 mm | 82.1% | 93.0% | 87.6% (81.3-93.0%) |
| Hybrid | GP | 258.0 mm | 82.1% | 90.7% | 86.4% (80.6-92.0%) |

The direct full zigzag is strongest under the current pseudo-reference. A GP
is not required for the best final direction result.

## Positive-Only Stopping

The policies never stop early to declare good contact. They stop only on a
stable actionable direction with measured severity evidence. GP also requires
high posterior gap probability; direct additionally requires five gap-like
points and a top-five severity threshold.

### Balanced policy

This policy requires two stable checkpoints after at least 50 mm.

| Route | Method | Mean selected | Mean saved | Balanced accuracy | Correct early / action | Wrong early / action | False early / no action |
|---|---|---:|---:|---:|---:|---:|---:|
| Zigzag 12 | Direct | **201.6 mm** | 83.8 mm | 84.0% | 72.6% | 20.2% | 9.3% |
| Zigzag 12 | GP | 212.1 mm | 73.3 mm | 82.3% | 70.2% | 13.1% | 9.3% |
| Spiral overlap | Direct | 217.1 mm | 70.0 mm | 83.5% | 75.0% | 10.7% | 14.0% |
| Spiral overlap | GP | 218.3 mm | 68.8 mm | **87.6%** | 76.2% | 7.1% | 9.3% |
| Hybrid | Direct | 208.7 mm | 49.3 mm | 82.3% | 70.2% | 13.1% | 9.3% |
| Hybrid | GP | 208.6 mm | 49.4 mm | 83.5% | 67.9% | 8.3% | 9.3% |

The shorter direct-zigzag result comes with a 20.2% wrong early-direction rate
among pseudo-reference action scans. Distance saving cannot be reported without
the associated error cost.

### Strict policy

This policy requires three stable checkpoints after at least 100 mm.

| Route | Method | Mean selected | Mean saved | Balanced accuracy | Correct early / action | Wrong early / action | False early / no action |
|---|---|---:|---:|---:|---:|---:|---:|
| Zigzag 12 | Direct | 263.0 mm | 22.3 mm | **90.6%** | 44.0% | 6.0% | 7.0% |
| Zigzag 12 | GP | 254.0 mm | 31.3 mm | 86.4% | 63.1% | 0.0% | 7.0% |
| Spiral overlap | Direct | 266.0 mm | 21.0 mm | 89.4% | 41.7% | 6.0% | 2.3% |
| Spiral overlap | GP | **255.4 mm** | **31.7 mm** | **90.6%** | 63.1% | 1.2% | 4.7% |
| Hybrid | Direct | 248.8 mm | 9.2 mm | 87.6% | 36.9% | 2.4% | 2.3% |
| Hybrid | GP | 237.8 mm | 20.2 mm | 87.0% | 60.7% | 1.2% | 4.7% |

The strict spiral GP policy is the clearest current case for GP: it keeps the
full-spiral balanced point estimate while saving about 11% of route distance.
However, its patient-bootstrap interval is broad (`84.9-95.3%`), its false
early-action rate is not zero, and the target is not clinical ground truth.

Compared with strict direct stopping on the same spiral, strict GP selects
`10.7 mm` earlier (paired 95% CI `4.9-16.3 mm` earlier), while its balanced
accuracy difference is `+1.2 points` with a CI crossing zero (`-4.8 to 6.7`).
This is evidence of a modest distance effect under one fixed policy, not proof
of higher real-world accuracy.

## Pareto Result

The complete-cohort checkpoint frontier contains early aggressive zigzag
points, direct zigzag at 150/250/full distance, GP spiral at 200 mm, and the
complete aggressive zigzag. No hybrid checkpoint lies on this retrospective
global frontier.

This does not make the hybrid experiment pointless. It remains a practical,
fully continuous route that combines edge-first observation with full nominal
spot coverage and has not been physically tested. It means only that the
current replay does not justify claiming that hybrid is already superior.

## Why GP Can Generalize To A New Scan

GP does not transfer an old patient's air-gap location to a new patient. It
transfers only a spatial smoothness assumption and then conditions on points
measured in the new scan.

The new empirical check sampled 100,000 point pairs per scan and used a
patient-cluster bootstrap:

| Separation | Severity correlation | 95% CI |
|---|---:|---:|
| 0-0.75 mm | 0.903 | 0.884-0.919 |
| 0.75-1.5 mm | 0.801 | 0.778-0.819 |
| 1.5-2.5 mm | 0.655 | 0.625-0.681 |
| 2.5-3.5 mm | 0.499 | 0.466-0.530 |
| 3.5-5 mm | 0.354 | 0.323-0.384 |
| 5-7 mm | 0.193 | 0.164-0.223 |
| 7-10 mm | 0.044 | 0.025-0.064 |

The empirical decay to approximately `1/e` around 4 mm is consistent with a
local covariance scale and the approximately 3 mm sensor spot. Correlation
beyond 10 mm becomes negative after within-scan standardization; that is a
finite-field/global-centering effect and is not evidence of a useful negative
physical dependency.

If an isolated gap is far from every traversed point, GP has no reliable local
evidence and may smooth it away. A route still has to bring the sensor near the
gap.

## Reproduction

```bash
PYTHON=/home/xg/miniforge3/envs/thz_lstm/bin/python3

OPENBLAS_NUM_THREADS=4 \
  $PYTHON hospital_airgap_gp/scripts/run_route_experiment.py

$PYTHON hospital_airgap_gp/scripts/analyze_route_tradeoff.py

$PYTHON hospital_airgap_gp/scripts/analyze_spatial_correlation.py

$PYTHON -m unittest discover -s hospital_airgap_gp/tests -v
```

Published tables and figures contain aggregate values only. Per-scan route
tables, patient-linked severity arrays, photographs, and raw hospital data are
excluded from the public repository.

## Next Experiment

The prospective protocol and ready-to-use schemas are here:

- [Next-week data collection plan](../../NEXT_WEEK_DATA_COLLECTION_PLAN.md)
- [数据采集计划（中文）](../../NEXT_WEEK_DATA_COLLECTION_PLAN_ZH.md)
- [CSV/JSON templates](../../data_collection_templates/README.md)

The decisive next label is not merely air-gap location. It is physical contact
state, whether the condition is correctable, intended action, and measured
post-action outcome.
