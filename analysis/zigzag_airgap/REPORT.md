# Eight-line zigzag THz air-gap evaluation

## Data audit

- 30 skin scans: six labels with five repetitions each.
- Every model input is an equal `8 x 80` grid; the original continuous paths contain 71-74 pulses per line.
- Maximum observed raw position spacing: 0.626 mm.
- Reference waveforms used by the 30 scans: 1.
- Capture interval: `2026-06-23T13:57:41.187702+01:00` to `2026-06-23T14:44:47.067851+01:00`.
- Labels were acquired in six chronological blocks. A model using only the scan index reaches **83.3%** leave-repetition-out accuracy. This is a strong session/order confound, so the 100% result below is not evidence of cross-day or cross-person generalization.

## Evaluation protocol

All numbers use leave-repetition-number-out evaluation: fold 1 tests all `*1` scans, fold 2 tests all `*2` scans, and so on. Temperature calibration and safety thresholds are fitted only from the outer training data.

| Lines | Logistic | Extra Trees | CNN+LSTM | Gap AUC | Gap recall | Good specificity |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 76.7% | 86.7% | 66.7% | 0.824 | 96.0% | 0.0% |
| 2 | 80.0% | 86.7% | 70.0% | 0.880 | 96.0% | 40.0% |
| 3 | 83.3% | 83.3% | 70.0% | 0.952 | 100.0% | 80.0% |
| 4 | 80.0% | 80.0% | 73.3% | 0.960 | 96.0% | 80.0% |
| 5 | 86.7% | 80.0% | 76.7% | 0.984 | 96.0% | 60.0% |
| 6 | 90.0% | 90.0% | 76.7% | 0.976 | 96.0% | 60.0% |
| 7 | 96.7% | 93.3% | 80.0% | 0.992 | 96.0% | 80.0% |
| 8 | 100.0% | 100.0% | 80.0% | 1.000 | 96.0% | 100.0% |

At seven lines, calibrated logistic regression reaches **96.7%** with a **4.0%** false-safe rate. At eight lines it reaches **100.0%** on these 30 scans. The CNN+LSTM reaches **80.0%** at eight lines and remains overconfident (`ECE=0.110`), so it should not be the sole decision model yet.

The binary safety gate at eight lines has air-gap recall **96.0%** and good-contact specificity **100.0%** under its calibration-only threshold. Its finite-sample interpretation still assumes future scans are exchangeable with this one session.

## Recommended model

Use a hierarchical decision:

1. A calibrated binary logistic model decides `air gap` versus `good contact`.
2. If a gap is present, the calibrated six-class logistic model supplies direction (`left/right/top/bottom/global`) and a conformal prediction set.
3. Keep CNN+LSTM as an auxiliary temporal model. Do not let it override the safety gate until substantially more independent sessions are available.
4. For automatic correction, require all eight lines for now. Seven-line output can be shown as provisional, but the observed `left2` sample was falsely declared good contact after seven lines.

## Confidence output

Return three fields rather than one raw softmax number:

- `gap_probability` from the binary gate.
- `direction_probability` from the direction classifier.
- `prediction_set` from conformal calibration; multiple labels mean `uncertain`.

A `good contact` command should only be issued when the safety gate passes. Any disagreement, multi-label conformal set, or out-of-distribution input should produce `uncertain` and finish the full scan.

## Required next dataset

The next collection must randomize label order and include separate sessions, fresh references, different arm/palm positions, and ideally different days or people. Split evaluation by entire session/person, not by scan. Until that dataset exists, these results are a within-session pilot rather than a deployable accuracy estimate.
