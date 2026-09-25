# ML-Based Air-Gap Correction for THz Scans

## 2026-09-25 ICRA / air-gap handoff backup

Start with [BACKUP_2026-09-25.md](BACKUP_2026-09-25.md) on branch
`backup/airgap-icra-handoff-20260925`. The current machine's filtered source
snapshot is in `snapshot_20260925/TERABOTICS/`, with file hashes and exclusions
in `snapshot_20260925/audit/`. Raw scans, recordings, credentials, and build
environments were not newly uploaded. Existing August files below are retained
as historical versions, not silently replaced by the September snapshot.

**Read the September handoff before using the historical deployment settings
or result claims below.** The paper has been submitted; this archive is not a
verification of the submitted final PDF, nor a validated robot release.

This repository records the development from a small scan-level LSTM pilot to
hospital-data spatial reconstruction, continuous stage routes, and a
physics-based synthetic THz study.

## 2026-08-09 Deployment Backup

The current dual-GP predictive-loss experiment, force-prior live client,
deployment GUI, model JSON files, focused tests, and compact result artifacts
are documented in [BACKUP_2026-08-09.md](BACKUP_2026-08-09.md). Raw scans,
ROS bags, videos, and large generated surfaces are intentionally excluded.

## Latest Result

The latest hospital replay compares direct measured evidence with GP at the
same continuous stage distance, adds a perimeter-first hybrid route, and uses
patient-cluster confidence intervals.

- The analysis includes 127 control/ROI scans from 64 patients; `excised=0`.
- The hybrid provides nominal full 3 mm spot coverage in `258.0 mm`, about
  `9.6%` shorter than the 12-pass zig-zag, but it is not on the current global
  checkpoint Pareto frontier.
- At 200 mm, spiral GP reaches `88.2%` balanced operational accuracy. Its
  patient-paired improvement over direct spiral is `+5.9` percentage points
  (95% CI `+0.5 to +11.7`).
- GP is not universally better. Complete direct zig-zag reaches `92.3%`
  balanced accuracy versus `88.2%` for GP.
- Under the strict spiral policy, GP selects `10.7 mm` earlier than direct
  (paired 95% CI `4.9-16.3 mm` earlier), with no demonstrated accuracy
  difference.
- Severity correlation falls from `0.903` below 0.75 mm to `0.044` at
  7-10 mm. GP supports local interpolation, not arbitrary hidden-gap discovery.

These accuracy values use the complete rule-derived THz severity field as a
pseudo-reference. They are not visual correctability labels or robot-action
outcomes.

Current route recommendation:

```text
primary physical comparison: zigzag_12 vs matched-overlap outer-in
practical candidate: outer perimeter followed by zig-zag interior
required endpoint: measured improvement after the robot action
```

Start with the complete bilingual study:

- [English](hospital_airgap_gp/README_EN.md)
- [中文](hospital_airgap_gp/README_ZH.md)
- [Latest route trade-off](hospital_airgap_gp/results/route_tradeoff/ROUTE_TRADEOFF_RESULTS.md)
- [最新路线结果（中文）](hospital_airgap_gp/results/route_tradeoff/ROUTE_TRADEOFF_RESULTS_ZH.md)
- [Next-week collection plan](hospital_airgap_gp/NEXT_WEEK_DATA_COLLECTION_PLAN.md)
- [下周采集计划](hospital_airgap_gp/NEXT_WEEK_DATA_COLLECTION_PLAN_ZH.md)
- [Standalone GP setup](hospital_airgap_gp/README_GP_SETUP_EN.md)
- [Short summary](hospital_airgap_gp/README.md)

## Repository Stages

### 1. Original LSTM pilot

The root `scripts/`, `models/`, and `data/` contain the original 31-scan pilot.
Its best six-class holdout result was `5/6 = 83.3%`, which is too small to
support a deployment claim.

### 2. Hospital fixed-pattern baseline

`hospital_airgap/` contains the earlier manual-label curation, fixed zig-zag
prefix models, and first spatial GP baseline:

- [English](hospital_airgap/README_EN.md)
- [中文](hospital_airgap/README_ZH.md)

### 3. Spatial GP, continuous routes, and synthetic THz

`hospital_airgap_gp/` contains the newest work:

- 127 control/ROI hospital scans with `excised=0`;
- sparse-line GP reconstruction and simple interpolation baselines;
- continuous zig-zag and outer-in route replay using stage distance;
- a map-free direct hospital baseline and continuous perimeter-first hybrid;
- patient-bootstrap time/accuracy, Pareto, and paired method contrasts;
- empirical within-scan severity spatial-correlation analysis;
- air-reference-calibrated multilayer THz simulation;
- explicit `quartz -> air gap -> skin` physics;
- frequency-dependent 2D spot averaging;
- dry-skin versus air-gap point modeling;
- direct, nearest, RBF, and GP positive stopping on 160 synthetic scenarios;
- bilingual limitations and next experiments;
- prospective manifest, trajectory, action, and ground-truth templates.

Hospital raw data, photographs, calibration files, patient-linked outputs, and
large generated arrays are intentionally excluded.

## Intended Use

This code is an offline research and experiment-design tool. It is not ready to
issue autonomous probe corrections or early good-contact decisions.
