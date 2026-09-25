# Claims and evidence ledger

## Confirmed from copied code and run artifacts

- The original PicoBot platform, its Cartesian impedance/set-point force
  controller, and axial-force contact logic are prior work from Dogra et al.,
  Scientific Reports 15, 4568 (2025), DOI 10.1038/s41598-025-88718-6.
- The markerless pose estimator was validated on five CAD-registered targets on
  a rigid PLA hand phantom with 60 estimates per target (300 total). It obtained
  3.84 mm mean position error and 3.91 degrees mean normal error. The ArUco
  marker was used only to form the ground-truth reference, not by the estimator.
- The final hardware validation used the copied predictive-loss deployment
  model; the public paper does not expose internal version names.
- The existing force controller detects contact from axial force and regulates
  normal contact; it predates this work.
- Transverse XY force was evaluated as an air-gap-direction cue and is used only
  as a quality-gated directional GP mean prior.
- The deployed GP uses independent amplitude and phase Matérn-5/2 kernels.
- Dense scalar-feature surfaces supervise off-route predictive loss, while
  deployment observes only the 4 mm-pitch, 4 mm-inset outer-in route. For the
  32 training scans, both the 161 route-context values and off-route targets
  were retrospectively sampled from feature surfaces interpolated from physical
  dense measurements. Raw waveforms were not spatially interpolated. This is
  seen-scan masked reconstruction, not prospective sparse acquisition.
- The 32 training scans comprise four independent directional contact series,
  not four equal groups: 8 toward -Y, 8 toward +Y, 5 toward -X, and 11 toward
  +X, each including a separate nominal zero-angle contact.
- The THz spot is approximately 3 mm in diameter. Local severity correlation
  after exclusion of the uncoded record is 0.903 below 0.75 mm, 0.499 at
  2.5--3.5 mm, and 0.044 at 7--10 mm. Cells farther than the 1.5 mm spot radius
  from the acquired path remain unassessed for control.
- The deployed CropBox accepts $0.15<d\leq0.8$ m, uses lateral half-width
  $0.02\sqrt{1.5-d}$ m, and retains $\pm5$ mm in depth.
- The deployed controller primarily uses an uncertainty-weighted probability
  gradient and falls back to a soft centroid only for suitable local gaps.
- Training-time force gates admitted 20/32 records and 11 additionally passed
  a label-only imposed-direction diagnostic; this is not a 11/20 online
  direction-accuracy result. The seen-scan force-on ablation did not improve
  mask F1 or uncertainty, and no force-related timing benefit is supported.
  The final hardware gates are stricter and use strength 0.05.
- The final correction configuration is gated and bounded, with a 20 mm
  retract, local roll/pitch about the lifted probe-tip TCP while its translation
  is held fixed, no more than two rounds, and at most 10 degrees cumulative
  rotation. Archived validation caps varied and are disclosed in the protocol.
- Validation records contain pre/post GP results, separate original-client
  square checks, correction decisions, commands, and failure/hold states.
- The original-client square scan is only an operational cross-check. It covers
  all 12 analyzed human trials but only five analyzed surrogate trials. Across
  paired pre-phases, binary agreement is 16/17; median centroid disagreement in
  four local-gap cases is 1.11 mm. It must not be called ground truth accuracy.
- The analyzed validation summaries currently contain 12 surrogate and 12
  human trials. Of the executed physical corrections, 4/7 surrogate and 6/8
  human trials improved; one additional human gap decision was withheld because
  the plane-fit gate did not support rotation. These are provisional aggregates
  until the inclusion window is frozen.
- The 12+12 analyzed rows are endpoint-complete records. Paired correction
  analysis is preconditioned on completed pre and comparable final recontact
  scans; incomplete acquisition/timeout records are excluded before outcome
  computation. Endpoint-complete unfavorable corrections remain in the cohort.
- Laboratory work used informed consent under BSREC 26/23-24. Historical
  hospital data came from the TERABOTICS study under HRA/HCRW approval,
  IRAS 270335, with informed consent before measurement. Human validation
  covers two volunteers at volar forearm, cheek, forehead, and medial lower leg.
- Logged pre-correction scans show a 35.9 s median for 10 genuinely shortened
  scans and 51.2 s for 14 full-distance scans. Eleven completed dense zig-zags had
  a median traversal time of 252.9 s. These are unpaired descriptive cohorts,
  not a controlled timing experiment.
- The no-GP square has 56 mm internal travel and median recorded time 33.82 s
  ($n=17$), but it uses a different route, timing window, and any-positive
  decision. It is not the same-route early-stop speed baseline. The dense
  274.4-s point-initialization-to-home interval excludes earlier air-reference
  acquisition.
- Early stopping was physically enabled in 17/24 pre-scans: 11 logged an
  executed condition, ten saved travel at 52--77 mm, and one occurred only at
  the 80 mm endpoint. Candidate conditions from the seven earlier
  monitoring-only bed scans must never be described as executed stops.
- Retrospective route replay uses 126 coded raster entries from 63
  subject/acquisition groups after exclusion of the uncoded record. At a
  matched 200-mm prefix, perimeter-first obtained 86.5% direction agreement and
  1.55-mm mean evidence-weighted centroid error, versus 81.0% and 1.82 mm for
  zigzag-12; this centroid is not the hard online centroid, and the overlapping
  confidence intervals preclude a strong superiority claim.
- The final model was replayed on 132 coded hospital rasters from 70
  subject/acquisition groups without fitting any
  model or decision parameter. Mean off-route normalized RMSE was 0.744
  amplitude and 0.520 phase, while threshold-mask F1 was 0.475. On the 79
  non-random review-flagged scans, binary accuracy/recall/specificity were
  54.4%/83.3%/36.7%, versus 41.8%/100%/6.1% for dense thresholding. The
  predicted scan-level location matched the reviewed region in 3/26 cases
  (11.5%) in the local-gap subset, versus 11/26 (42.3%) for the dense rule. The
  cohort overlaps the 126-entry route study by
  119 scan IDs, so the 126 and 132 counts are not additive. This must be
  presented as retrospective domain-shift
  stress testing, because outer-in samples are nearest-waveform proxies and
  labels are scan-level visual judgments.
- The user confirms that hospital data were acquired from patients recruited
  for skin-cancer measurements: `ROI` denotes the clinically selected
  lesion-centred region, and `control` denotes a healthy comparison site.
  These names are acquisition-site labels, not air-gap labels or model inputs.
  Young et al., *Advanced Photonics Research* 6(6), 2400195 (2025), DOI
  10.1002/adpr.202400195, is now cited for the related clinical protocol and
  for coupling between surface roughness, imperfect contact, and THz contrast.
  The manuscript does not call every ROI a histologically confirmed cancer.
- Frozen case replay: T065 control gives `global_gap`, so its centroid is
  diagnostic and cannot be presented as a correction command; frozen versus
  dense centroid separation is 2.093 mm. T067 ROI gives the exact reviewed
  `middle_left_gap` class, reports `left`, and has 1.091-mm frozen-versus-dense
  centroid separation. Hospital data did not physically execute correction.
- T065 `IMG_4129` is matched to its control scan. T067 `IMG_4146` is a later
  adjacent-control contextual view, while the ROI endoscope and ROI THz map are
  file matched. There is no saved endoscope-to-THz calibration for either
  case, so endoscope images must remain labelled unregistered and centroids
  must be overlaid only in THz coordinates.

## Required from the user or remote machine

- Final remote controller commit or confirmation that copied code is final.
- Empirical procedure and dataset originally used to fix the inherited `-1.5`
  feature threshold; the copied records confirm it was held fixed during the
  current model fitting and evaluations but do not contain its derivation.
- Remote confirmation that the current validation-summary inclusion window,
  failed-trial handling, and repeated-correction policy are final.
- The 12 analyzed bed rows contain five repeated angle combinations and must
  not be presented as independent contact geometries.
- The copied GP training artifact contains 32 scans across four directional
  series, but the recorded angle counts and ranges are not four identical
  $0{:}2{:}14^\circ$ series. The manuscript therefore states the verified total,
  four directions, and a predefined inclination range without inventing a
  balanced per-direction schedule.
- End-to-end duration for the entire correction cycle; scan-only timing is now
  audited from timestamps.

## Claims that must not be made without more evidence

- The compliant bed is electromagnetically equivalent to human skin.
- Transverse force reliably identifies air-gap direction.
- GP uncertainty is clinically calibrated.
- The current pilot human data establish population-level efficacy.
- The existing platform or force controller was developed in this paper.
