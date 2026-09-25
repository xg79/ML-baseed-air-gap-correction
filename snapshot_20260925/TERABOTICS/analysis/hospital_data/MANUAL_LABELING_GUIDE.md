# Manual Air-Gap Labeling Guide

## What To Check

In each patient/date folder, open:

```text
_airgap_review/
```

Files ending with `__REVIEW.png` need manual checking.

Files ending with `__OK.png` are lower-priority pseudo-labels. You can skip them at first, or spot-check them later.

Files from `excised_ROI` are excluded from training because they are excised tissue and often have a ring of air gap. They do not need first-pass manual labeling unless you specifically want to audit them.

The current pseudo-label threshold is tuned conservatively for this first pass: it uses `BASE_THRESHOLD = -2.0`, which marks fewer subtle/non-visible signal changes as air gap than the earlier `-1.5` setting.

Use the images in:

```text
_airgap_review/external_photos/
```

to compare against endoscope and external camera photos.

## What To Edit

Edit the central file:

```text
analysis/hospital_data/hospital_manual_labels_grid11.csv
```

For each checked scan, fill:

```text
manual_label_11class
manual_notes_11class
```

Leave the original `pseudo_label` and `label_11class` columns unchanged.

## Allowed Labels

Use one of:

```text
good_contact
global_gap
bottom_left_gap
bottom_center_gap
bottom_right_gap
middle_left_gap
middle_center_gap
middle_right_gap
top_left_gap
top_center_gap
top_right_gap
uncertain
```

Use `uncertain` when the visual evidence is unclear, mixed, or the automatic plot does not match the photos.

## Training Scope

First-pass training should use only:

```text
ROI
control
```

Do not use:

```text
excised_ROI
calibration without coordinates
test / unknown folders
not_labelable rows
```

## Quick Rule

- Good contact: no obvious air-gap region.
- Global gap: broad/overall poor contact, not localised to one small area.
- 3x3 labels: choose the grid cell containing the main air-gap region.
- Uncertain: when you are not comfortable choosing one cell.
