# Hospital THz Air-Gap Pseudo-Label Pipeline

This workspace contains hospital THz scans organised by date, patient ID, and region type.

The first pipeline stage creates pseudo-labels for air-gap review. It does not train an ML model yet.

## Idea

The full zigzag scan is used as the best available reference for pseudo-label generation. Early scans, such as the first 1, 2, 4, or 8 lines, should later be used only as model inputs to test whether early measurements contain enough information for air-gap decisions.

The labels produced here are pseudo-labels, not perfect ground truth. They should be checked manually using the review plots.

## Scripts

Inspect data:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/inspect_hospital_data.py --root .
```

Generate pseudo-labels:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/generate_hospital_pseudolabels.py --root .
```

Create manual review plots:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/make_manual_review_plots.py --csv analysis/hospital_data/hospital_pseudolabels_grid11.csv
```

Create an 11-class 3x3-grid label table:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/add_grid11_labels.py
```

Copy review plots back into each original scan folder:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/distribute_review_plots.py
```

Import external camera and processed endoscope photos into each review folder:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/import_external_photos.py --workspace-root . --mode hardlink
```

After manual checking, save an edited copy as:

```text
analysis/hospital_data/hospital_manual_labels_grid11.csv
```

If labels were edited in Excel, curate the manual labels:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/curate_manual_grid11_labels.py
```

Build interpolated THz feature surfaces and extract reusable scan patterns:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/build_surface_patterns.py
```

Train baseline models:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/train_surface_pattern_baselines.py
```

Then merge final labels:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/merge_manual_labels.py
```

## Output

- `analysis/hospital_data/hospital_pseudolabels.csv`
- `analysis/hospital_data/hospital_pseudolabels_grid11.csv`
- per-folder `_airgap_review/` sidecar folders
- per-folder `_airgap_review/external_photos/` sidecar folders
- `data/hospital_processed/airgap_labels/*_airgap.npz`
- `analysis/hospital_data/manual_review_plots/*.png`
- `analysis/hospital_data/hospital_final_labels.csv`
- `analysis/hospital_data/external_photo_import_index.csv`
- `analysis/hospital_data/external_photo_unmatched.csv`
- `analysis/hospital_data/hospital_final_labels_grid11_curated.csv`
- `analysis/hospital_data/hospital_training_labels_grid11_curated.csv`
- `analysis/hospital_data/surface_pattern_index.csv`
- `data/hospital_processed/surface_patterns/*_surface_patterns.npz`
- `analysis/hospital_data/model_runs/*`

## Notes

- Raw hospital data are not modified.
- Files without coordinates are marked as `not_labelable`.
- The current rule is adapted from the previous threshold-based air-gap client.
- The current base threshold is `-2.0`, which is intentionally less sensitive than the earlier `-1.5` setting so first-pass labels focus more on visually obvious air gaps.
- `excised_ROI` scans are excluded from training because the tissue is excised and often has a peripheral air-gap ring.
- Low-confidence, partial, or ambiguous scans are marked for manual review.
