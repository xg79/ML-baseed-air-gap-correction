# Hospital THz Air-Gap, Continuous Routes, and Gaussian Processes

[中文](README_ZH.md) | [Short index](README.md)

## Conclusions First

### July 2026 hospital replay update

The latest analysis adds a direct hospital baseline, a continuous
perimeter-first hybrid, patient-cluster bootstrap intervals, Pareto analysis,
paired method contrasts, and an empirical spatial-correlation check.

- At 200 mm, spiral GP has `88.2%` balanced operational accuracy and improves
  over direct on the same route by `5.9` points (paired 95% CI `0.5-11.7`).
- Complete direct zig-zag is better than complete zig-zag GP (`92.3%` versus
  `88.2%`), so GP does not dominate.
- Under the strict spiral policy, GP selects `10.7 mm` earlier than direct on
  the same route (paired 95% CI `4.9-16.3 mm`), while the accuracy-difference
  interval crosses zero.
- The hybrid covers the measured footprint within the nominal 3 mm spot radius
  in `258.0 mm`, about `9.6%` shorter than zig-zag 12, but is not on the
  retrospective global checkpoint Pareto frontier.
- Severity correlation is `0.903` below 0.75 mm and `0.044` at 7-10 mm. GP is
  locally defensible but cannot infer a distant isolated gap.

These values still use the complete rule-derived THz severity field as a
pseudo-reference. Detailed results and the prospective plan are here:

- [Route trade-off](results/route_tradeoff/ROUTE_TRADEOFF_RESULTS.md)
- [Next-week collection plan](NEXT_WEEK_DATA_COLLECTION_PLAN.md)
- [Collection schemas](data_collection_templates/README.md)

### 1. How does the system decide without a GP?

The non-GP method is not a raw-amplitude guess. The final synthetic experiment
uses this direct pipeline:

```text
new 1,504-point THz waveform
    -> 32 stable frequencies
    -> log amplitude + cos(phase) + sin(phase)
    -> 96 physics features
    -> point air-gap probability
    -> inspect the traversed prefix every 25 mm
    -> average the five highest measured probabilities
    -> stop positively above a validation-selected threshold
```

The code calls this method `direct`. It receives the same measured point
probabilities as the GP, but performs no 2D interpolation and uses no GP
posterior. Its final stopping threshold, `0.355`, is selected only on validation
scenarios.

### 2. Does GP reduce time?

**Stopping early reduces travel relative to a complete route, but GP does not
provide additional travel reduction over the direct rule.**

| Route | Complete distance | Direct mean saving* | GP mean saving* |
|---|---:|---:|---:|
| Outer-in spiral | 281.8 mm | 74.9% | 74.9% |
| 12-pass zig-zag | 285.0 mm | 69.3% | 68.9% |

\* Conditional on a gap being present in the 24 positive synthetic test
scenarios.

The saving comes from the route reaching a gap and the measured points
providing strong positive evidence. Good-contact and dry-only cases are not
stopped early as safe; they still require the complete route. Route distance
is only a time proxy under constant stage speed and excludes acceleration,
corners, and controller latency.

### What can a 2D surface do?

Interpolating a complete hospital raster into a 2D surface allows arbitrary
continuous routes to be queried offline. This is useful for screening zig-zag,
spiral, and new patterns, but:

- interpolated points are not independent THz measurements;
- the surface cannot restore spatial detail absent from the source raster;
- evaluating a route on a surface from the same complete raster is
  retrospective replay;
- a synthetic physics surface supports genuinely arbitrary routes, but has a
  simulation-to-real gap.

Surface reconstruction is therefore an efficient route-design tool. Final
performance still requires prospective acquisition along the real route.

### 3. Which route is better?

No route dominates every location:

| Gap location | Zig-zag GP median fraction | Outer-in GP median fraction |
|---|---:|---:|
| Left | 17.5% | 26.6% |
| Right | 26.3% | 17.7% |
| Top | 8.8% | 8.9% |
| Bottom | 78.9% | 17.7% |
| Center | 48.2% | 71.0% |
| Global | 8.8% | 8.9% |

Therefore:

- if the final target is confirmed to be tilt-correctable edge gaps, an outer
  perimeter first is the more promising research route;
- if center gaps matter or the system must establish complete good contact, a
  12-pass zig-zag is more balanced and conservative;
- the most useful next physical candidate is a continuous hybrid:

```text
one outer perimeter, followed by a zig-zag interior
```

The hybrid has now been evaluated retrospectively, but it has not been
physically or prospectively validated.

### 4. What does GP contribute?

GP improves field reconstruction, not discovery of a completely unobserved
gap:

| Route and distance | Nearest RMSE | RBF RMSE | GP RMSE |
|---|---:|---:|---:|
| Zig-zag, 100 mm | 0.189 | 0.205 | **0.152** |
| Zig-zag, full | 0.100 | 0.088 | **0.086** |
| Spiral, 100 mm | 0.167 | 0.140 | **0.116** |
| Spiral, full | 0.098 | 0.085 | **0.084** |

Nominal 95% GP intervals cover only about `55-76%` of the synthetic field.
The current posterior standard deviation is overconfident and is not suitable
for a robot safety decision.

## Scope Of This Branch

This branch contains the full follow-up since
`codex/gp-spatial-baseline-bilingual`:

1. Reimplemented the hospital spatial GP from the latest task prompt.
2. Restricted hospital analysis to control and ROI; rejected every excised
   path.
3. Compared prefix, uniform, and progressive sparse-line patterns.
4. Replaced line count as a time proxy with continuous stage distance.
5. Compared continuous zig-zag and outer-in routes without teleporting.
6. Tested positive-only GP stopping.
7. Refactored the THz pulse model with a real air layer, dry skin, and 2D spot
   averaging.
8. Used the confirmed local air-only calibration to produce synthetic
   waveforms.
9. Trained a dry-versus-gap point model.
10. Compared direct, nearest, RBF, and GP on 160 synthetic scenarios.
11. Audited GP uncertainty calibration and retained the negative result.

## Why The Problem Changed

Early work used LSTMs, linear models, and scan-level classes:

```text
good_contact, left, right, top, bottom, global
```

An 11-class 3x3-location extension was considered. Hospital review exposed a
target-definition problem:

- scars, dryness, protrusions, and lesions can look gap-like in THz;
- local curvature can create a real gap that probe rotation cannot correct;
- very small visible gaps may not justify an action;
- internal anomalies are not necessarily adjustable air gaps;
- scan-level location labels remain sparse and heterogeneous.

This phase therefore separates:

```text
point-level THz gap evidence
        +
2D severity/probability reconstruction
        +
continuous-route positive stopping
```

`correctable_by_tilt / non_correctable / good_contact` remains a future
human-defined robot target. A GP must not invent it.

## Hospital Spatial GP

### Data restrictions

The final hospital GP batch uses:

```text
127 scans from 64 patients
control: 64
ROI:     63
excised: 0
```

The code checks both manifest region type and source path. A path containing
`excised` is rejected even if its manifest row is wrong. Calibration is a
reference, not a training scan.

### Target

Each waveform is first converted to:

```text
amp_gap_evidence   = -amp_error_log
phase_gap_evidence = -phase_error_log
combined_severity  = max(amp_gap_evidence, phase_gap_evidence)
```

The GP input is only `(x,y)`, and its target is measured point-level
`combined_severity`. It does not receive all 1,504 raw samples.

### Sparse-line result

Most hospital scans contain about 22 lines, not the assumed 24. The exact GP
uses 24 evenly selected points per included line to control cubic cost.

| Lines | Best pattern | Scan fraction | GP RMSE | Centroid error | Direction agreement | False-safe |
|---:|---|---:|---:|---:|---:|---:|
| 2 | progressive | 9.2% | 0.501 | 3.50 mm | 54.3% | 42.4% |
| 4 | uniform | 18.4% | 0.358 | 2.14 mm | 72.4% | 20.7% |
| 6 | progressive | 27.5% | 0.277 | 1.75 mm | 76.4% | 17.4% |
| 8 | uniform | 36.7% | 0.233 | 1.45 mm | 75.6% | 13.0% |
| 12 | progressive | 54.7% | 0.220 | 1.42 mm | 89.7% | 7.7% |

Main findings:

- an ordinary prefix is poor because it covers only one side;
- acquisition order matters more than choosing GP;
- GP does not consistently beat RBF, linear, or nearest;
- nominal 95% coverage is only 73.9% for uniform eight-line GP;
- the full THz severity scan is not independent manual air-gap truth.

Detailed aggregate outputs:

- [GP_RECONSTRUCTION_RESULTS.md](results/hospital_sparse_gp/GP_RECONSTRUCTION_RESULTS.md)
- [gp_reconstruction_summary.csv](results/hospital_sparse_gp/gp_reconstruction_summary.csv)

## Hospital Continuous-Route Replay

The section below records the earlier four-route replay. The newer direct,
hybrid, patient-bootstrap, and Pareto analysis supersedes it for current
route-selection claims: [latest route trade-off](results/route_tradeoff/ROUTE_TRADEOFF_RESULTS.md).

Sparse-line work used line count as a rough time proxy, while stage travel
dominates the real system. The next experiment replayed continuous paths over a
surface derived from each complete hospital raster.

### Routes

```text
zigzag_12:       about 285 mm, 12-pass full coverage
spiral_overlap:  about 287 mm, outer-to-inner, same overlap
zigzag_8:        about 197 mm, aggressive 3 mm pitch
spiral_3mm:      about 201 mm, aggressive 3 mm pitch
original raster: about 490 mm mean
```

The complete 12-pass zig-zag and overlap spiral have almost the same distance.
The spiral changes what is observed first; it does not make complete
same-overlap coverage shorter.

At a matched 200 mm budget:

| Route | GP RMSE | Centroid error | Direction agreement | Missed action |
|---|---:|---:|---:|---:|
| Spiral overlap | 0.253 | 1.54 mm | 85.8% | 8.3% |
| Zig-zag 12 | 0.277 | 1.83 mm | 81.1% | 16.7% |

Hospital replay positive stopping saved about 24-26%, but false early action
on no-action scans remained 9.3%. Requiring three stable checkpoints reduced
wrong direction while leaving only about 11% saving, and did not remove the
no-action error.

No hospital spiral was measured. These values are retrospective raster replay,
not prospective clinical validation.

Detailed reports:

- [ROUTE_EXPERIMENT_RESULTS.md](results/hospital_route_replay/ROUTE_EXPERIMENT_RESULTS.md)
- [ROUTE_EXPERIMENT_RESULTS_ZH.md](results/hospital_route_replay/ROUTE_EXPERIMENT_RESULTS_ZH.md)

## Synthetic THz Physics

### Refactor and air-gap fix

The source `THz_pulse_modelling.py` was left unchanged. The isolated refactor
is `scripts/thz_physics_model.py`.

The source created `d_air_i`, but that value did not enter the final
`n_list/d_list`, so changing air-gap thickness did not alter the multilayer
Fresnel model. The new model explicitly uses:

```text
air -> quartz -> air gap -> 12 SC layers
    -> 6 epidermis layers -> dermis
```

### Calibration

The confirmed local air-only calibration gives:

```text
effective reference frequency: 0.721 THz
time-domain noise std:          0.0201
waveform length:                1504
```

The calibration contains an instrument reference and is not published. Users
must provide the relative path configured locally.

### Skin and gap ranges

```text
normal H0: 0.15-0.35
dry H0:    0.05-0.15
H1:        0.50-0.70
H2:        0.60-0.80
d0:        20-50 um
d1:        70-100 um
air gap:   0-2.0 mm, 25 um library step
visible maxima: 0.5, 0.75, 1.0, 1.5, 2.0 mm
```

Dry patches change only `H0`. This tests water-content change versus a true air
layer inside the model, but does not yet model scars, lesions, or roughness.

### Frequency-dependent spot

The current explicit assumption is:

```text
FWHM(f) = 3 mm * 0.721 THz / f
```

This gives `14.42-1.80 mm` over `0.15-1.20 THz`. Every frequency coherently
averages the 2D complex electric field with its Gaussian spot. A measured beam
profile must replace this assumption.

### Stable feature-frequency correction

The first implementation sampled 32 equally spaced frequencies. Several fell
on quartz-air Fabry-Perot nulls and produced unrealistic ratios. The final
pipeline:

1. divides the band into 32 intervals;
2. selects maximum reference power inside each interval;
3. avoids low-SNR nulls;
4. adds complex spectral noise derived from calibration.

The physics sweep gives:

```text
dry H0=0.10 feature distance: 0.231
0.05-2.0 mm gap distance:     2.67-3.29
```

This establishes separation inside one simulator family, not in real skin.

## Synthetic Dataset And Training

The final data design was deliberately tightened:

1. early edge gaps incorrectly spanned an entire edge;
2. they were replaced by localized boundary-touching wedges/ellipses;
3. scenario count increased from 72 to 160;
4. checkpoint spacing decreased from 50 to 25 mm;
5. skin profiles increased from eight to ten after audit showed only one test
   profile;
6. the final profile split is disjoint `6 train / 2 validation / 2 test`.

Final dataset:

```text
160 scenarios
96 train / 32 validation / 32 test
20 scenarios per class
22 x 21 mm field
0.5 mm grid, 45 x 43 = 1935 points
8 complete 1,504-sample waveform examples per scenario
```

Scenario classes:

```text
good_contact, dry_only,
left_gap, right_gap, top_gap, bottom_gap,
center_gap, global_gap
```

The point model is an L2-regularized logistic model implemented with
NumPy/SciPy because the local scikit-learn installation is incompatible with
the installed NumPy. Inputs are log amplitude, cosine phase, and sine phase at
32 frequencies, giving 96 features.

| Split | Accuracy | Sensitivity | Specificity | Precision | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| Train | 97.36% | 99.89% | 96.66% | 89.18% | 99.95% |
| Validation | 96.15% | 99.88% | 95.09% | 85.23% | 99.94% |
| Test | 96.79% | 99.86% | 96.01% | 86.44% | 99.93% |

These are synthetic-domain values and are not clinical accuracy.

## Direct, Nearest, RBF, And GP

### Direct

```text
score = mean(top five observed point probabilities)
stop when score exceeds a validation-selected threshold
```

Advantages:

- lowest computation;
- no 2D fit;
- stops as soon as the route has measured strong gap evidence;
- saves the same route distance as GP here.

Limitations:

- no gap extent or centroid;
- no uncertainty over unmeasured regions;
- isolated high outliers require stability rules and real calibration.

### Nearest

Nearest is fast and preserves sharp boundaries, but copies one high value over
a large Voronoi region. This can make stopping evidence appear stronger and
provides no uncertainty.

### RBF

RBF produces a smooth field and often approaches GP reconstruction with
simpler computation. It has no probabilistic posterior, and extrapolation can
produce unstable shapes.

### GP

The GP uses normalized `(x,y)`, a Matern-5/2 kernel, and at most 192 prefix
observations. Its positive stop score is:

```text
top 1% mean of (posterior mean - 0.5 * posterior std)
```

Advantages:

- usually lowest whole-field RMSE at matched distance;
- posterior mean and standard deviation;
- estimates spatial extent after nearby evidence has been measured.

Limitations:

- cannot discover an isolated gap with no nearby observation;
- exact GP cost is cubic in observations;
- early centroid is not always better than nearest/RBF;
- uncertainty is substantially overconfident;
- no additional stopping-distance reduction was measured.

## Final Synthetic Route Result

Test includes 24 gap and eight good-contact/dry-only scenarios. Every stopping
threshold is selected only on validation data.

| Route | Method | Gaps detected | Negative false stops | Median scanned | Mean saving on gaps |
|---|---|---:|---:|---:|---:|
| Spiral | Direct | 24/24 | 0/8 | 17.7% | 74.9% |
| Spiral | Nearest | 24/24 | 0/8 | 17.7% | 74.9% |
| Spiral | RBF | 24/24 | 0/8 | 17.7% | 75.6% |
| Spiral | GP | 24/24 | 0/8 | 17.7% | 74.9% |
| Zig-zag | Direct | 24/24 | 0/8 | 21.9% | 69.3% |
| Zig-zag | Nearest | 24/24 | 0/8 | 21.9% | 69.7% |
| Zig-zag | RBF | 24/24 | 0/8 | 21.9% | 69.3% |
| Zig-zag | GP | 24/24 | 0/8 | 21.9% | 68.9% |

`0/8` is a small idealized synthetic negative set, not a real false-positive
guarantee.

### GP uncertainty

| Route | Nominal-95% coverage at 25 mm | Full-route coverage |
|---|---:|---:|
| Zig-zag | 74.1% | 56.0% |
| Spiral | 75.8% | 54.8% |

Posterior standard deviation shrinks faster than actual error as observations
increase. Fixed kernels, a non-Gaussian probability target, missing propagation
of point-model uncertainty, and simulator mismatch all remain.

Complete reports:

- [SYNTHETIC_THZ_GP_RESULTS.md](results/synthetic_route_gp/SYNTHETIC_THZ_GP_RESULTS.md)
- [SYNTHETIC_THZ_GP_RESULTS_ZH.md](results/synthetic_route_gp/SYNTHETIC_THZ_GP_RESULTS_ZH.md)

## GP, SLAM, And Adaptive Routes

The current GP is not SLAM:

- stage `(x,y)` is known, so robot pose is not estimated;
- GP estimates only the contact/gap spatial field;
- SLAM jointly solves localization and mapping, while this problem has no
  localization ambiguity.

The shared idea is a spatial map with uncertainty. GP could therefore be one
component of future active sensing. The algorithm corresponding to the
original adaptive-route idea would:

```text
use measured local evidence and map uncertainty
to select the next adjacent continuous stage segment
that maximizes expected action information per travel distance
```

It must explicitly model:

- no stage teleportation;
- movement dominating THz sampling time;
- turning, velocity, and acceleration cost;
- no safe declaration based only on a low GP mean in unmeasured space;
- positive stopping once action evidence is sufficient;
- stricter coverage and risk requirements for negative/good-contact stopping.

This branch compares fixed continuous routes. It does not implement online
next-segment replanning and should not be described as completed GP-SLAM.

## Repository Layout

```text
hospital_airgap_gp/
├── README.md
├── README_ZH.md
├── README_EN.md
├── requirements.txt
├── configs/
│   ├── gp_config.yaml
│   ├── route_experiment.yaml
│   └── synthetic_thz_config.yaml
├── scripts/
│   ├── inspect_gp_inputs.py
│   ├── build_severity_dataset.py
│   ├── select_sparse_lines.py
│   ├── fit_gp_reconstruct.py
│   ├── evaluate_gp_reconstruction.py
│   ├── run_gp_pipeline.py
│   ├── route_common.py
│   ├── run_route_experiment.py
│   ├── thz_physics_model.py
│   ├── synthetic_thz_common.py
│   ├── generate_synthetic_thz_dataset.py
│   └── run_synthetic_gp_experiment.py
└── results/
    ├── hospital_sparse_gp/
    ├── hospital_route_replay/
    ├── synthetic_thz/
    └── synthetic_route_gp/
```

## Reproduction

Install:

```bash
python3 -m pip install -r hospital_airgap_gp/requirements.txt
```

The hospital pipeline requires the local private manifest, raw scans, and
feature cache:

```bash
python3 hospital_airgap_gp/scripts/run_gp_pipeline.py
python3 hospital_airgap_gp/scripts/run_route_experiment.py
```

For synthetic data, point the configured calibration path to the local air-only
calibration:

```bash
python3 hospital_airgap_gp/scripts/generate_synthetic_thz_dataset.py

OPENBLAS_NUM_THREADS=4 \
python3 hospital_airgap_gp/scripts/run_synthetic_gp_experiment.py
```

The public repository intentionally excludes:

- hospital raw waveforms, photographs, and per-patient outputs;
- the calibration file;
- the 111 MB generated synthetic dataset;
- the 20 MB reflection library.

Scripts recreate the generated binaries locally while avoiding patient-linked
files and large binary history in Git.

## Current Research Decision

1. **Route order and positive stopping produce the time saving, not GP.**
2. **GP currently contributes 2D reconstruction; its uncertainty is not ready.**
3. **Outer-first suits an edge prior; zig-zag suits unknown location and full coverage.**
4. **Synthetic accuracy must not be reported as clinical performance.**
5. **Early good-contact decisions require independent real validation.**
6. **Actionable versus non-actionable contact labels remain necessary.**

## Next Experiments

1. Measure the real frequency-dependent beam profile.
2. Acquire phantoms spanning known gap thickness, dryness, and curvature.
3. Add roughness, scar, lesion, curvature, reference drift, and stage error.
4. Randomly alternate zig-zag, outer-in, and hybrid routes on the same physical
   state.
5. Record real stage time, velocity, acceleration, and corner delays.
6. Calibrate point probability and GP uncertainty on independent
   patients/sessions.
7. Use false action, missed actionable gap, direction error, and real seconds
   saved as primary endpoints instead of map RMSE alone.
