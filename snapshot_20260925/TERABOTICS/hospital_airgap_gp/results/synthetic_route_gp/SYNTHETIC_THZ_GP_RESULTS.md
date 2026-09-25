# Synthetic THz Signal and Continuous-Route GP Experiment

## Objective

This experiment extends `/home/xg/Documents/THz_pulse_modelling.py` into a
controlled 2D simulator and asks:

1. Can a physics-based model distinguish a surface-water (`H0`) dry-skin
   change from a true air gap?
2. Along a continuous zig-zag or outer-first route, does a GP stop earlier
   than measured point evidence, or reconstruct the air-gap field from less
   stage travel?

This is a synthetic-domain feasibility experiment, not hospital or robot
validation.

## Physics model

The source script was left unchanged. The isolated implementation is:

```text
hospital_airgap_gp/scripts/thz_physics_model.py
```

The model:

- uses the air-only `26.04.25/T030/calibration.npz` file to recover the
  incident pulse and noise level;
- obtains a power-weighted reference frequency of `0.721 THz` and a measured
  time-domain noise standard deviation of `0.0201`;
- explicitly inserts the air layer as
  `quartz -> air gap -> stratum corneum`;
- uses a `0–2.0 mm` gap library at `25 um` resolution, visible scenario maxima
  of `0.5–2.0 mm`, and a separate `0.05–0.2 mm` sensitivity sweep;
- represents dry skin by changing only `H0` from the normal `0.15–0.35` range
  to `0.05–0.15`;
- coherently averages the complex electric field with a Gaussian spot:

```text
FWHM(f) = 3 mm * 0.721 THz / f
```

  This gives `14.42–1.80 mm` over `0.15–1.20 THz`. It is a documented optical
  assumption, not a measured beam profile.
- selects 32 stable reference-power frequencies, avoiding quartz-air
  Fabry-Perot nulls, and adds complex spectral noise derived from T030.

In the physics sweep, dry `H0=0.10` has a 96-feature distance of `0.231` from
contact, while `0.05–2.0 mm` gaps have distances of `2.67–3.29`. The simulator
therefore makes dry skin and gaps separable, but this does not establish the
same separation in real skin.

## Synthetic dataset

```text
scenarios:        160
train/val/test:   96 / 32 / 32
scenarios/class:  20
field:            22 x 21 mm
grid:             0.5 mm, 45 x 43 = 1935 points
```

Classes are `good_contact`, `dry_only`, four localized edge gaps,
`center_gap`, and `global_gap`. Edge gaps touch their assigned boundary but
are localized along it. Ten skin profiles are isolated as
`6 train / 2 validation / 2 test`; test profiles never enter point-model
training. Each scenario also stores eight complete 1,504-sample waveforms for
traceability.

## Point gap model

The point model uses log amplitude, cosine phase, and sine phase at 32 stable
frequencies, for 96 features. Its threshold is selected on validation data
with at least 95% specificity.

| Split | Accuracy | Sensitivity | Specificity | Precision | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| Train | 97.36% | 99.89% | 96.66% | 89.18% | 99.95% |
| Validation | 96.15% | 99.88% | 95.09% | 85.23% | 99.94% |
| Test | 96.79% | 99.86% | 96.01% | 86.44% | 99.93% |

These figures establish learnability inside the simulator only. Train and test
still share the same multilayer model family.

## Continuous routes

Both routes start at the upper-left corner, sample every `0.5 mm`, and evaluate
an online decision every `25 mm`.

| Route | Length | Samples | Design |
|---|---:|---:|---|
| `zigzag_12` | 285.0 mm | 573 | continuous 12-pass zig-zag |
| `spiral_outer_in` | 281.8 mm | 575 | 1.91 mm-pitch outer-to-inner spiral |

The GP uses at most 192 uniformly subsampled observations from the current
prefix. This is a positive-only stopping experiment; it never stops early to
declare `good_contact`.

Each policy threshold is selected independently on validation data. The test
set contains 24 gap and 8 good/dry scenarios:

| Route | Method | Gaps detected | Negative false stops | Median scanned fraction | Mean fraction saved over all gaps |
|---|---|---:|---:|---:|---:|
| Spiral | Direct points | 24/24 | 0/8 | 17.7% | 74.9% |
| Spiral | Nearest | 24/24 | 0/8 | 17.7% | 74.9% |
| Spiral | RBF | 24/24 | 0/8 | 17.7% | 75.6% |
| Spiral | GP lower confidence bound | 24/24 | 0/8 | 17.7% | 74.9% |
| Zig-zag | Direct points | 24/24 | 0/8 | 21.9% | 69.3% |
| Zig-zag | Nearest | 24/24 | 0/8 | 21.9% | 69.7% |
| Zig-zag | RBF | 24/24 | 0/8 | 21.9% | 69.3% |
| Zig-zag | GP lower confidence bound | 24/24 | 0/8 | 21.9% | 68.9% |

The `0/8` result is based on a small idealized synthetic negative set and must
not be interpreted as a real false-positive rate. Nearest triggers early
because a high point is copied across a large Voronoi cell; it provides no
uncertainty and is not automatically the safer policy.

## Route-location trade-off

Median test fraction scanned by the GP policy:

| Gap location | Zig-zag | Outer-in spiral |
|---|---:|---:|
| Left | 17.5% | 26.6% |
| Right | 26.3% | 17.7% |
| Top | 8.8% | 8.9% |
| Bottom | 78.9% | 17.7% |
| Center | 48.2% | 71.0% |
| Global | 8.8% | 8.9% |

Outer-first acquisition helps bottom and edge gaps but delays center gaps.
Its value therefore depends on the real distribution of actionable gap
locations. A GP cannot discover an isolated center gap before the route
approaches it.

## Field reconstruction

At matched stage distances, GP posterior-mean RMSE is generally lower than the
nearest and RBF baselines:

| Route and distance | Nearest RMSE | RBF RMSE | GP RMSE | GP median centroid error |
|---|---:|---:|---:|---:|
| Zig-zag, 100 mm | 0.189 | 0.205 | **0.152** | 3.02 mm |
| Zig-zag, 150 mm | 0.153 | 0.171 | **0.119** | 1.43 mm |
| Zig-zag, full | 0.100 | 0.088 | **0.086** | 0.53 mm |
| Spiral, 100 mm | 0.167 | 0.140 | **0.116** | 1.24 mm |
| Spiral, 150 mm | 0.168 | 0.134 | **0.122** | 1.08 mm |
| Spiral, full | 0.098 | 0.085 | **0.084** | 0.49 mm |

Lower global RMSE does not guarantee a better early centroid. At zig-zag
100 mm, nearest centroid error is `2.41 mm`, below the GP's `3.02 mm`.
At full coverage all three methods are effectively tied near `0.48–0.53 mm`.

## GP uncertainty

The nominal 95% GP interval is substantially overconfident:

| Route | Coverage at 25 mm | Full-route coverage |
|---|---:|---:|
| Zig-zag | 74.1% | 56.0% |
| Spiral | 75.8% | 54.8% |

Posterior standard deviation is therefore not controller-grade confidence.
The fixed kernel, non-Gaussian probability target, simulator mismatch, and
missing propagation of point-classifier uncertainty all contribute.

## Conclusions

1. The model can generate synthetic THz waveforms for pretraining and pipeline
   tests.
2. Within this model, multi-frequency amplitude and phase distinguish dry
   `H0` changes from air gaps.
3. GP does not reveal an unseen gap earlier than the route observes evidence;
   direct positive stopping is as early or earlier here.
4. GP's measurable benefit is a smoother, lower-RMSE 2D field and an
   uncertainty variable that still requires calibration.
5. Outer-first scanning helps edge gaps but substantially delays center gaps.
6. These results are not ready for robot control or early `good_contact`
   decisions.

## Next experiment

1. Measure the real frequency-dependent beam profile.
2. Acquire phantom data spanning known gap thickness, dryness, and curvature.
3. Add roughness, scar/lesion, curvature, reference drift, and stage error as
   domain randomization.
4. Prospectively alternate `zigzag_12` and `spiral_outer_in` and record real
   stage time.
5. Calibrate point probability and GP uncertainty on independent real
   validation patients before any controller decision.

Full tables and figures are in this directory. Generated fields and waveform
examples are in `hospital_airgap_gp/results/synthetic_thz/`.
