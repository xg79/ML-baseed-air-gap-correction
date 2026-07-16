# ML-Based Air-Gap Correction for THz Scans

This repository contains a pilot LSTM workflow for classifying THz air-gap conditions from early perimeter-scan measurements.

The model predicts one of six scan-level classes:

- `no_gap`
- `left`
- `right`
- `top`
- `bottom`
- `global_or_unclear`

## Current Pilot Result

Using the current 31 scans, the best pilot model is the 1-edge LSTM:

- Holdout accuracy: `5/6 = 83.3%`
- Full-dataset accuracy: `28/31 = 90.3%`
- Main holdout error: `left` was predicted as `bottom`

This result is promising but not final, because the holdout set currently has only one sample per class.

## Hospital Fixed-Pattern Follow-Up

A newer hospital-data experiment is available in:

```text
hospital_airgap/
```

It includes bilingual documentation, manual-label curation notes, fixed zigzag scan-prefix evaluation, line-by-line binary early prediction, a spatial Gaussian-process baseline, and selected baseline models.

Start here:

- English: `hospital_airgap/README_EN.md`
- 中文: `hospital_airgap/README_ZH.md`
- GP result: `hospital_airgap/results/GP_SPATIAL_BASELINE_EN.md`
- GP 结果: `hospital_airgap/results/GP_SPATIAL_BASELINE_ZH.md`

## Intended Use

The model should be used to guide adaptive scanning, not to generate fake THz measurements. A practical workflow is:

1. Scan an initial edge.
2. Predict the likely air-gap class.
3. Add more measurement points near the predicted region.
4. Fall back to the full scan when confidence is low.

More data is needed before this can be used as an automatic time-saving scan controller.

## Run

```bash
python3 scripts/01_extract_features.py
python3 scripts/02_make_dataset.py
python3 scripts/03_train_lstm.py --dataset data/processed/lstm_dataset/1edge_dataset.npz --model models/best_lstm_1edge.pt
python3 scripts/04_evaluate_lstm.py --dataset data/processed/lstm_dataset/1edge_dataset.npz --model models/best_lstm_1edge.pt
```
