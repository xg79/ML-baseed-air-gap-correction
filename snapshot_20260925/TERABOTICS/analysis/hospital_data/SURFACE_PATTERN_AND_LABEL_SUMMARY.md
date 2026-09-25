# Surface Pattern And Label Summary

## Manual Label Curation

Manual labels were read from:

```text
analysis/hospital_data/hospital_manual_labels_grid11.csv.xlsx
```

Because the active Python environment does not include `openpyxl`, the Excel file is parsed with a small standard-library XLSX reader in:

```text
scripts/curate_manual_grid11_labels.py
```

Outputs:

```text
analysis/hospital_data/hospital_manual_labels_grid11.from_excel.csv
analysis/hospital_data/hospital_final_labels_grid11_curated.csv
analysis/hospital_data/hospital_training_labels_grid11_curated.csv
analysis/hospital_data/hospital_unresolved_training_review.csv
```

Manual labels were entered in `manual_label`. The curation script maps them into `manual_label_11class_normalized` and `final_label_11class`.

Special handling:

- `good_contact_scar` is mapped to `good_contact`.
- `manual_artifact_type=scar` records the scar/artifact information.
- `global_air` is mapped to `global_gap`.
- Labels like `middle_left` are mapped to `middle_left_gap`.

Training rows after curation:

```text
total training rows: 127
manual labels: 83
pseudo OK labels: 44
unresolved reviewed training candidates: 2
scar/artifact rows: 16
```

The unresolved rows are kept out of `hospital_training_labels_grid11_curated.csv`.

Training class distribution:

```text
good_contact: 84
middle_left_gap: 20
bottom_left_gap: 7
global_gap: 4
bottom_center_gap: 4
top_left_gap: 3
top_right_gap: 2
middle_right_gap: 2
middle_center_gap: 1
```

## Surface And Pattern Extraction

Surface/pattern files were generated with:

```text
scripts/build_surface_patterns.py
```

Outputs:

```text
data/hospital_processed/surface_patterns/*_surface_patterns.npz
analysis/hospital_data/surface_pattern_index.csv
```

Generated files:

```text
surface pattern npz files: 127
failed files: 0
disk usage: about 21 MB
```

Each `.npz` contains:

```text
surface: (6, 64, 64)
pattern_grid_16: (6, 16, 16)
pattern_grid_32: (6, 32, 32)
pattern_first_1_lines: (6, 1, 128)
pattern_first_2_lines: (6, 2, 128)
pattern_first_4_lines: (6, 4, 128)
pattern_first_8_lines: (6, 8, 128)
```

Default features:

```text
p2p
peak_amp
peak_delay
energy
amp_rmse
phase_rmse
```

`air_flag` and `air_score` are intentionally excluded by default because they are derived from the old rule-based detector. They can be enabled with `--features all` for debugging or ablation experiments.

Default interpolation:

```text
linear interpolation with nearest-neighbor fill outside the convex hull
```

Optional Gaussian/RBF interpolation can be tested with:

```bash
/home/xg/miniforge3/envs/thz_lstm/bin/python3 scripts/build_surface_patterns.py --method gaussian_rbf
```

## Training Recommendation

This is enough for a first baseline experiment, but not enough for a final robot policy model.

Recommended first experiments:

1. Binary model: `good_contact` vs `any_actionable_gap`.
2. Coarse direction model: `good_contact`, `left`, `right`, `top`, `bottom`, `global`.
3. Full 11-class model only as an exploratory benchmark because several classes have fewer than 5 examples.

Use patient/date grouped splits rather than random row splits, otherwise near-duplicate ROI/control scans from the same patient can leak into both train and test.
