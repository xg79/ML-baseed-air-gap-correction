# Progressive ML-Based THz Air-Gap Correction

[中文说明](README_zh-CN.md)

This repository studies how to detect and localize a THz probe air gap using
the **smallest useful number of continuous scan lines**. The objective is not
to wait for a complete raster scan and it is not to require 100% confidence.
The intended controller predicts after every completed zigzag line and stops
early when the estimated correction risk is low enough.

The repository now contains:

- the original square/perimeter LSTM pilot;
- a robot-free client for repeated skin acquisition with one air reference;
- a Windows Flask server that owns the THz device and M30XY stage;
- an eight-line continuous zigzag scan;
- progressive classical and CNN+LSTM evaluation;
- calibrated confidence, conformal prediction sets, and a binary safety gate;
- the current 30-scan pilot results and plots.

Raw skin measurements are intentionally not committed.

## The Decision Objective

The model is evaluated after line 1, after lines 1-2, and so on through line 8.
At line `k`, it only sees the first `k` acquired lines. It never uses future
unscanned measurements.

A practical early-stop policy should be:

1. Complete a minimum number of continuous lines.
2. Estimate `air gap` versus `good contact`.
3. If a gap is likely, estimate `left`, `right`, `top`, `bottom`, or `global`.
4. Correct immediately when the direction is stable and the calibrated risk
   is below a validated threshold.
5. Otherwise acquire the next line.
6. Return `uncertain` rather than forcing an unsafe `good contact` decision.

This is a **risk-threshold decision**, not a requirement for a displayed
probability of 100%. In fact, the current eight-line logistic model has 100%
accuracy on this pilot split but only 89.1% mean calibrated confidence. Those
are different quantities.

Early correction is asymmetric:

- A confident air-gap direction can trigger a correction before all lines are
  complete.
- Declaring `good contact` should be more conservative because a false-safe
  result leaves a real gap uncorrected.

The current dataset is too small and too confounded to set a production stop
threshold. It is sufficient to implement and compare the progressive method.

## Current Dataset

The evaluated session contains 30 skin scans:

| Class | Scans |
|---|---:|
| `left` | 5 |
| `right` | 5 |
| `top` | 5 |
| `bottom` | 5 |
| `good_contact` | 5 |
| `global` | 5 |

Each model input has:

```text
8 lines x 80 positions x 1504 THz time samples
```

Continuous movement produced 71-74 raw pulses per line. These irregularly
spaced pulses were interpolated onto 80 equal spatial positions. Both the raw
and fixed-length versions are saved by the acquisition client.

All 30 scans used one air reference, as intended for rapid repeated
acquisition within the session.

## Signal Features

The classical models use the same physical idea as the previous perimeter
project. Every measured waveform is converted to nine point-level features:

1. stage `x`;
2. stage `y`;
3. peak-to-peak amplitude of the second THz pulse;
4. maximum absolute amplitude;
5. main peak delay;
6. signal energy;
7. log amplitude error relative to the air reference;
8. log phase error relative to the air reference;
9. the legacy air-gap threshold flag.

The frequency-domain comparison is based on:

```text
(sample second pulse / sample first pulse)
------------------------------------------------
(reference second pulse / reference first pulse)
```

Amplitude and phase errors are calculated over the `0.1-1.0 THz` band.

For the logistic and Extra Trees models, each observed line is divided into
10 spatial bins. The binned features are flattened and supplemented with the
mean, standard deviation, 10th percentile, and 90th percentile over the
observed prefix.

## Models

### Calibrated logistic regression

This is the current primary model. It is strongly regularized and works well
with the small dataset. It outputs six-class probabilities for:

```text
left, right, top, bottom, good_contact, global
```

### Extra Trees

This is a nonlinear classical baseline. It reaches the same eight-line pilot
accuracy but is slightly weaker at seven lines.

### CNN+LSTM

The temporal model is not removed:

```text
one scan line -> 1-D CNN encoder
eight ordered line embeddings -> LSTM
one prediction after every line
```

The CNN learns variation inside a line and the LSTM learns progression across
lines. With only 30 scans, however, it has more capacity than the data can
support and currently underperforms the regularized logistic model. It is kept
as an auxiliary temporal model until more independent sessions are collected.

### Binary safety gate

A separate logistic model predicts only:

```text
air_gap vs good_contact
```

If the gate detects a gap, the six-class model provides the correction
direction. Separating safety from direction makes the cost of a false-safe
decision explicit.

## Progressive Results

All results use leave-repetition-number-out evaluation. Fold 1 tests all
`*1` samples, fold 2 tests all `*2` samples, and so on. Temperature fitting
and safety thresholds use only the outer training data.

| Completed lines | Logistic | Extra Trees | CNN+LSTM | Gap AUC |
|---:|---:|---:|---:|---:|
| 1 | 76.7% | 86.7% | 66.7% | 0.824 |
| 2 | 80.0% | 86.7% | 70.0% | 0.880 |
| 3 | 83.3% | 83.3% | 70.0% | 0.952 |
| 4 | 80.0% | 80.0% | 73.3% | 0.960 |
| 5 | 86.7% | 80.0% | 76.7% | 0.984 |
| 6 | 90.0% | 90.0% | 76.7% | 0.976 |
| 7 | 96.7% | 93.3% | 80.0% | 0.992 |
| 8 | 100.0% | 100.0% | 80.0% | 1.000 |

The seven-line logistic model makes one error:

```text
left2 -> good_contact
```

The eight-line safety gate still produces one threshold error:

```text
right4 gap probability = 0.547
fold safety threshold = 0.559
```

Therefore the present result does **not** mean that the controller must always
scan eight lines. It means that an early-stop threshold cannot yet be claimed
safe from this single session. With randomized multi-session data, the same
evaluation can select the smallest prefix satisfying a chosen maximum
false-safe risk.

![Progressive model comparison](analysis/zigzag_airgap/model_comparison.png)

![Safety gate](analysis/zigzag_airgap/safety_gate_metrics.png)

![Eight-line confusion matrix](analysis/zigzag_airgap/classical_confusion_matrix.png)

## Confidence Estimation

Raw neural-network softmax is not treated as trustworthy confidence.

### Temperature scaling

The model scores are converted using:

```text
calibrated probability = softmax(score / T)
```

`T` is fitted on held-out calibration data inside each outer training fold.
This implementation constrains `T >= 1`, so calibration may soften an
overconfident model but cannot make it artificially sharper.

Temperature scaling changes probabilities, not the predicted class.

### Conformal prediction sets

The classical evaluation also produces 80% and 90% conformal prediction sets.
Instead of always returning one label, the model may return:

```text
{left}
```

or, when uncertain:

```text
{left, global}
```

A multi-label or empty-evidence situation should continue scanning rather
than trigger a forced correction.

### Recommended controller output

The online controller should report:

```text
gap_probability
direction_probability
prediction_set
completed_lines
decision = correct | continue | uncertain
```

The stop threshold must be selected from independent sessions according to
the acceptable false-safe and wrong-direction costs. It should not be chosen
from these same 30 samples.

## How the Plots Are Produced

`scripts/summarize_zigzag_evaluation.py` loads the JSON and out-of-fold NPZ
results and draws the model comparison with Matplotlib.

`scripts/evaluate_zigzag_safety_gate.py` draws:

- ROC AUC versus completed lines;
- air-gap recall versus completed lines;
- good-contact specificity versus completed lines.

`scripts/evaluate_zigzag_classical.py` draws the progressive classical curves
and the eight-line confusion matrix.

All plotted points are out-of-fold predictions. They are not training
accuracy.

## Important Data Limitation

The six classes were collected in six chronological blocks:

```text
left -> right -> top -> bottom -> good_contact -> global
```

A model using only the acquisition index reaches 83.3% leave-repetition-out
accuracy. This proves a strong time/order confound. Consequently, the current
100% eight-line result is a within-session pilot and not evidence of
cross-day, cross-position, or cross-person generalization.

The next dataset should:

- randomize label order;
- contain several independently initialized sessions;
- capture a fresh reference per session;
- vary arm and palm position;
- include different days and preferably different people;
- split evaluation by complete session/person.

## Installation

Analysis environment:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

The Windows hardware server additionally requires:

- Thorlabs Kinesis;
- `pythonnet`;
- Flask;
- access to TeraSmart ScanControl.

## Repeated Acquisition Without the Robot

On the Windows THz/stage computer:

```powershell
python windows_zigzag_flask_server.py
```

On the Linux collection computer:

```bash
PYTHON=python3 ./run_multi_capture.sh \
  --server-url http://192.170.10.10:5000 \
  --stage-serial 101536604 \
  --num-lines 8 \
  --samples-per-line 80 \
  --radius 7
```

The workflow captures one air reference, then repeatedly waits for the user
to reposition the skin/object and confirm the next scan. It does not start
ROS, the robot, or a local Flask server.

## Run the Evaluation

Pass the raw session directory explicitly:

```bash
PYTHON=python3 ./run_zigzag_evaluation.sh \
  /path/to/session_YYYYMMDD_HHMMSS \
  analysis/zigzag_airgap
```

The included `analysis/zigzag_airgap/` directory contains the current pilot
metrics, predictions, report, and plots.

## Repository Layout

```text
scripts/01_* ... 04_*              original perimeter LSTM pilot
scripts/scan_patterns.py           continuous scan pattern generation
scripts/zigzag_ml_common.py        feature preparation
scripts/evaluate_zigzag_classical.py
scripts/evaluate_zigzag_safety_gate.py
scripts/evaluate_zigzag_lstm.py
scripts/summarize_zigzag_evaluation.py
multi_air_gap_capture.py           Linux repeated-capture client
windows_zigzag_flask_server.py     Windows hardware Flask server
analysis/zigzag_airgap/            current derived results
```

The detailed generated report is available at
[`analysis/zigzag_airgap/REPORT.md`](analysis/zigzag_airgap/REPORT.md).
