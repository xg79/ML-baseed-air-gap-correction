# Next-Week Data Collection Plan

## One-Minute Summary

The current retrospective analysis can compare continuous routes and GP versus
direct measured-point decisions, but it cannot establish robot-operable
accuracy. Its reference is the complete rule-derived THz severity raster, not
an independently verified correctable action.

Next week should therefore produce two separate datasets:

1. **Locked-contact route comparison:** compare `zigzag_12`, matched-pitch
   outer-in spiral, and perimeter-first hybrid routes without changing probe
   contact during a trial.
2. **Closed-loop action validation:** in separate trials, test whether an early
   direction decision leads to a measurable improvement after the robot acts.

Keep physical gap location, whether the gap is correctable, and action outcome
as separate labels. The first pilot is for pipeline and variance estimation,
not a final paper-level sample size.

## What Is Already Available Before New Collection

The repository now supports:

- continuous route replay at fixed stage-distance checkpoints;
- a direct baseline that uses only points already traversed;
- GP field reconstruction from the same traversed points;
- 12-pass zigzag, 8-pass zigzag, outer-in spiral, and a continuous
  outer-perimeter-then-interior-zigzag route;
- positive-only early stopping, with no early declaration of safe contact;
- patient-cluster bootstrap confidence intervals;
- distance-versus-accuracy Pareto analysis;
- empirical hospital-severity spatial autocorrelation analysis.

These analyses are retrospective. Spiral and hybrid routes are sampled from an
interpolated complete hospital raster; they have not yet been physically
acquired in hospital.

## Study Questions

### Route study

At the same continuous stage distance or elapsed stage time:

- Which route first detects an actionable air gap?
- Which route identifies the correct roll/pitch direction?
- How often does each route issue an action on good or non-correctable contact?
- How much distance and time can be saved relative to `zigzag_12`?

### Closed-loop study

- Is the predicted direction physically correct?
- Does the applied correction reduce visual gap area and THz severity?
- Does it avoid worsening contact?
- Can the system stop early while maintaining predefined safety limits?

## Ground Truth: Three Separate Layers

Do not collapse these fields into one 11-class label.

### 1. Physical contact state

Record what is physically or visually present:

- `good_contact`
- `visible_air_gap`
- `small_air_gap`
- `dry_skin_or_low_water_mimic`
- `scar_or_lesion_mimic`
- `local_bump_or_depression`
- `natural_curvature`
- `global_poor_contact`

Store a mask or polygon when possible, plus gap position and approximate
thickness. External and corrected-endoscope images should be linked to the
same `setup_id`.

### 2. Correctability and intended action

Record independently:

- `correctable`: `yes`, `no`, or `uncertain`
- `intended_action`: `left`, `right`, `top`, `bottom`, `global`, or
  `no_action`
- optional location: the 3 x 3 cell or a continuous centroid

A central pocket, dry patch, scar, or curvature-related gap can be physically
real but still have `intended_action=no_action` if probe rotation cannot fix
it.

### 3. Action outcome

After an action, record:

- applied roll/pitch and displacement;
- visual gap area before and after;
- THz severity before and after;
- whether contact improved, stayed unchanged, or worsened;
- whether a human operator accepted the result.

This outcome is the strongest target for a robot-control paper.

## Recommended Pilot Conditions

Use at least 24 independent locked-contact configurations:

| Condition | Minimum configurations | Purpose |
|---|---:|---|
| Good contact | 4 | False-action control |
| Dry or other non-gap mimic | 4 | Specificity control |
| Correctable edge gap: left/right/top/bottom | 12, three per direction | Direction and early detection |
| Central or non-correctable pocket | 2 | Physical gap but no useful rotation |
| Global poor contact | 2 | Global-action case |

Repeat at least six configurations from complete reset to estimate setup and
operator repeatability. These counts are a technical pilot only. Use the
observed between-configuration variance and class-specific error rates to
power the subsequent study.

For visible controlled gaps, start with several thickness levels around and
above 1 mm rather than a single thickness. Record the actual spacer or tilt
setting; do not infer thickness from the THz response.

## Route Acquisition Protocol

For each locked-contact configuration:

1. Lock the probe, sample, and stage geometry.
2. Capture external and corrected-endoscope images.
3. Acquire a dense reference raster before route testing.
4. Acquire all three continuous routes in randomized order:
   `zigzag_12`, `spiral_overlap`, and `hybrid_perimeter_zigzag`.
5. Do not adjust the probe during these three route scans.
6. Include travel to the route start in the measured time if the real system
   must perform that travel.
7. Acquire a second dense reference raster after route testing.
8. Exclude or flag the configuration if the before/after references show
   material contact drift.

The spiral pitch should match the 12-pass zigzag overlap for the primary fair
comparison. A 3 mm spiral and 8-pass zigzag may be retained as aggressive
secondary routes.

Balance air-gap direction against route order and start corner. Otherwise an
outer-first route or a fixed top-left start receives an artificial advantage
for particular gap locations.

## Closed-Loop Protocol

Use a separate reset for every closed-loop trial:

1. Create and document the contact condition.
2. Run one selected route with online checkpoints.
3. Log the direct and GP decisions without changing thresholds.
4. Trigger only an actionable positive decision; do not declare safe contact
   early in the first study.
5. Apply the recorded robot correction.
6. Repeat imaging and acquire a confirmation THz scan.
7. Record improvement, no change, worsening, or abort.

Do not use the same trial both for fixed-route comparison and action outcome:
the robot action changes the field being evaluated.

## Primary Metrics

Report stage distance and elapsed stage time, not only line count.

- action-detection sensitivity;
- exact action-direction accuracy among actionable cases;
- no-action specificity;
- false-action rate among no-action cases;
- wrong-direction rate;
- post-action improvement rate;
- median and mean distance/time saved;
- 95% patient- or setup-cluster confidence intervals.

For a single summary score, the current analysis uses:

```text
balanced operational accuracy = mean(
    exact action-direction rate,
    no-action specificity
)
```

Always publish the two components as well. A high overall accuracy can be
misleading when action and no-action classes are imbalanced.

## Model Evaluation Rules

- Freeze route definitions, severity threshold, and stopping thresholds before
  the prospective test set.
- Split by subject or physical setup, never by scan point.
- Keep all repeats of one setup in the same split.
- Compare GP with direct measured-point evidence at identical checkpoints.
- Calibrate GP uncertainty on a validation set before using it in a stop rule.
- Report results by gap direction, gap thickness, correctability, and mimic
  subtype.
- Treat 3 x 3 location prediction as secondary until each cell has enough
  independent cases. Robot action labels remain the primary endpoint.

## Required Files

Use one stable `setup_id` across routes, images, dense references, and actions.
Templates are in `data_collection_templates/`.

```text
session_folder/
├── scan_manifest.csv
├── ground_truth.json
├── calibration/
├── images/
├── dense_reference_before/
├── dense_reference_after/
└── routes/
    └── route_instance/
        ├── waveforms.npz
        ├── trajectory.csv
        ├── actions.csv
        └── quality_flags.csv
```

The waveform file should retain raw waveform index, time axis, air reference,
and calibration identifier. The trajectory must include timestamp, `(x,y,z)`,
cumulative path distance, stage velocity, route progress, waveform index, and
checkpoint identifier.

## Go/No-Go Check After the Pilot

Proceed to a larger prospective study only if:

- all route trajectories are physically continuous and reproducible;
- dense references before and after show acceptable drift;
- intended action can be assigned consistently;
- action outcome is measurable;
- direct and GP policies can be replayed from logs without manual repair;
- confidence intervals and failure cases can be computed by independent setup.

Do not select GP because it produces a smooth map. Retain it only if it improves
the time-versus-action trade-off or provides calibrated uncertainty beyond the
direct baseline.
