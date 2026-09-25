# Severity Versus Manual Hospital Review

## Summary

- Manually reviewed control/ROI scans: `83`
- Matched region-specific endoscope images: `71`
- Exact 11-class severity/manual agreement: `19.3%`
- Binary gap/no-gap severity/manual agreement: `41.0%`
- Severity-rule gap calls: `83/83`
- Manual scar-artifact cases: `16`

The severity rule uses `combined_severity > 2`. A scan is labelled
good contact below area fraction `0.01`, global gap at or above
`0.35`, and otherwise by the 3x3 cell containing the
severity-excess-weighted centroid.

## Ground-Truth Limitation

These figures do **not** compare against pixel-level air-gap ground truth.
The manual review provides one scan-level class (`good_contact`, `global_gap`,
or one 3x3 location). Some small, scar-related, dry-skin, or non-correctable
contact defects were intentionally labelled as good contact for the robot
action objective. The endoscope images are visual evidence but are not
registered to THz stage coordinates.

The 83 manually reviewed scans were selected non-randomly, primarily from
cases requiring review. The agreement percentages therefore diagnose target
mismatch in this reviewed subset; they are not unbiased estimates of hospital
cohort accuracy.

The thresholded THz mask is a deterministic view of the severity target and
must not be treated as independent validation. Proper kernel training should
use patient-level splits, and proper physical validation still requires
registered manual masks or controlled gap geometry.

## Outputs

- `severity_manual_agreement.csv`: per-scan labels and agreement indicators
- `severity_manual_overview.png`: aggregate confusion and distributions
- `figures/`: one severity/manual/photo comparison per scan
