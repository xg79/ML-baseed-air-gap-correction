# PicoBot air-gap paper: recovered project memory

This file records the current evidence-backed understanding of the project so
the paper can continue even if the original remote Codex conversation is not
available. It should be updated whenever remote code or new experiments arrive.

## Paper objective and contribution boundary

- Target: ICRA 2027, double-anonymous, official eight-page maximum; the current
  writing target is six pages including references.
- Prior work, not a contribution here: the PicoBot hardware, robot integration,
  Cartesian impedance/set-point force controller, and axial-force contact
  detection. Cite Dogra et al., Scientific Reports 15, 4568 (2025).
- Contribution 1: a general markerless target-selection, tracking, and pose
  initialization pipeline for arbitrary accessible body regions, extending
  beyond the earlier marker-based PicoBot workflow and face-specific landmark
  method.
- Contribution 2: THz-based residual air-gap detection and safe physical
  correction using sparse scanning, self-supervised dual GPs, uncertainty-aware
  spatial inference, and lift--rotate--recontact control.

## Markerless pose pipeline

1. The operator clicks a target in the live RGB image.
2. CoTracker3-Online tracks that point without requiring a fiducial marker or a
   predefined facial landmark.
3. Aligned depth back-projects the point to 3-D.
4. A depth-adaptive CropBox selects a local point cloud; surface normals are
   sign-aligned and their quaternions are averaged using the Markley/Gramkow
   eigenvector method. The copied implementation accepts depth
   $0.15<d\leq0.8$ m, sets the lateral half-width to
   $\rho(d)=0.02\sqrt{1.5-d}$ m, and retains $\pm5$ mm around the target depth.
5. Hand-eye calibration transforms the target pose to the robot frame.

Validation used a rigid PLA hand phantom, five CAD-registered targets, and 60
estimates per target (300 total). An 18.8 mm ArUco marker supplied only the
ground-truth reference. The reported mean position error is 3.84 mm and mean
surface-normal error is 3.91 degrees. The manuscript uses the formula from the
copied executable implementation; any conflicting draft formula is treated as
superseded unless the remote final commit proves otherwise.

## Why a second contact-correction stage is necessary

The pose normal is an initialization, not a guarantee of complete contact.
Depth noise, skin compliance, local roughness, and the finite THz probe window
can turn a few degrees of normal error into a partial air gap. Axial force is
useful for detecting initial contact and regulating load. Separate experiments
with transverse x/y force showed that it is not a consistently reliable
air-gap-direction signal, so it is never the sole correction cue.

## THz decision signal and self-supervised GP

- Feature comparison led to continuous log-amplitude and phase-error fields.
- The operational air-gap decision is `amplitude <= -1.5 OR phase <= -1.5`.
  This empirical threshold is applied after GP prediction; it is not the GP
  regression target.
- Early training directly on human skin was unstable because anatomical
  depressions, uneven/dry skin, and tissue-dependent THz variation were
  entangled with contact. Kernel training therefore uses dense scans of a
  compliant hospital-bed surrogate. Threshold transfer to skin is evaluated
  experimentally and must not be claimed as material equivalence.
- Predictive-loss v3 trains two independent anisotropic Matérn-5/2 GPs by
  predicting off-route continuous amplitude/phase features. The physical dense
  waveforms are first converted pointwise to scalar features; only these
  feature samples are linearly interpolated into 161x161 surfaces. The 161
  route-context values are then retrospectively sampled from each surface, and
  linearly supported 0.5-mm cells farther than 1.5 mm from the route provide
  targets in three equally weighted distance bands. Raw waveforms are never
  spatially interpolated. This is seen-scan masked spatial self-supervision,
  not prospective sparse acquisition, and uses no manually labelled masks.
- The copied artifact contains 32 dense scans in four independent directional
  contact series: gap toward -Y, 8 scans at 0:2:14 degrees; +Y, 8 scans at
  {0,2,4,6,8,10,14,18}; -X, 5 scans at 0:2:8; and +X, 11 scans at 0:2:20.
  Each series contains its own zero-angle contact. Deployment physically
  follows a continuous rectangular outer-in route with 4 mm pitch and 4 mm
  inset.
- The THz spot is approximately 3 mm in diameter. Air-gap patches and measured
  signal are strongly correlated locally (severity correlation 0.903 below
  0.75 mm, 0.499 at 2.5--3.5 mm, and 0.044 at 7--10 mm after excluding the
  uncoded scan), with approximately 1/e decay near 4 mm. Only cells within one
  spot radius of the acquired path may drive a decision; farther cells remain
  unassessed.
- The exact frozen deployment route stored in the validation logs has ten
  vertices and 80 mm nominal travel. It must be shown separately from the
  denser 200 mm candidate paths used in retrospective route selection; those
  candidate paths are design evidence, not the route used in closed-loop
  validation.
- The transverse-force direction, when quality checks pass, contributes only a
  weak GP mean prior (strength 0.05) and does not reduce posterior uncertainty.
- Training-time force gates admitted 20/32 traces; 11 additionally passed an
  offline label-only imposed-direction diagnostic. This is not a 11/20
  accuracy because nominal zero-angle contacts are included and the labelled
  diagnostic is not available online. A seen-scan strength-0.1 ablation gave
  force-off/force-on F1 0.810/0.797, centroid offset 1.069/1.013 mm, and equal
  0.749 uncertain fraction. There is no evidence that force shortened stopping;
  final hardware uses stricter gates and strength 0.05.
- Copied normalized off-route metrics: v3 RMSE 0.756 amplitude and 0.548 phase,
  versus v2 0.951 and 0.718. Mask F1 is lower for v3 (0.702 vs. 0.805), which
  must be reported as a trade-off rather than hidden.

## Correction logic

The controller converts the GP outputs to an uncertainty-weighted gap
probability field. A plane fitted to probability logits supplies the primary
gradient direction; a local soft centroid is a fallback for suitable compact
gaps. Reliability, contrast, gradient, plane-fit, area, coverage, and saturation
gates can hold the robot instead of commanding an uncertain correction.

Do not conflate centroid quantities. The deployed hard online centroid is the
arithmetic mean of the largest radius-connected cluster within acquired spot
support and is used for state/direction stability. The correction fallback is
an uncertainty-weighted soft probability centroid. The route-study
1.55/1.82-mm values compare evidence-weighted centroids, the 1.15-mm GP
training diagnostic compares full-field hard centroids with the dense mask,
and the 1.11-mm legacy value is cross-detector disagreement in a common THz
frame; none is independent physical ground truth.

Roll/pitch commands are bounded (normally 1--6 degrees; centroid fallback at
most 4 degrees), with at most two correction rounds and 10 degrees cumulative
rotation. The axis mapping in the copied deployment is roll = negative THz-y
and pitch = negative THz-x. Before changing orientation the robot stops force
control, retracts 20 mm along negative tool-z, holds the lifted probe-tip TCP
translation fixed while composing local roll/pitch about that TCP, and then
recontacts the same nominal target.
This avoids dragging the probe across patient tissue. The loop stops on good
contact or inadequate absolute/relative improvement.

## Validation state on 2026-08-26

- Current copied completed logs: 12 compliant-bed trials and 12 human pilot
  trials. Bed validation used separate acquisitions on the same physical bed
  surface used for training. The human logs cover two volunteers at volar
  forearm, cheek, forehead, and medial lower leg sites.
- The legacy square-perimeter client is an operational cross-check, not ground
  truth. It covers all 12 human trials but only the final five surrogate trials.
  Pre-phase binary decisions agree in 16/17 paired trials; for the four paired
  local-gap cases, median cross-detector centroid disagreement is 1.11 mm (IQR
  0.56--1.96 mm). Global-gap centroids are not used for this comparison. On the
  final five bed trials, pre agreement is 4/5; the disagreement has only 5/307
  legacy-positive samples. The three executed bed rotations have 3/3 matched
  final decisions, but only one becomes contact-adequate by both rules.
- Executed physical correction improved 4/7 surrogate trials and 6/8 human
  trials. One additional human gap decision was withheld because its
  plane-fit gate did not support rotation. The remaining records include
  good-contact holds and unsuccessful corrections; none should be silently
  removed.
- Median absolute gap-area reduction among executed corrections is 0.0677 on
  the surrogate and 0.2335 on humans. Six of 15 executed corrections reached
  the operational contact-adequate criterion. These numbers remain
  provisional until inclusion rules are frozen.
- Physical early stopping was enabled in 17/24 pre-scans; 11/17 logged an
  executed stop condition, but one occurred at the 80-mm endpoint and saved no
  travel. The other ten genuinely shortened scans had a median wall time of
  35.9 s, versus 51.2 s for 14 full-distance scans. The first seven bed scans
  were monitoring-only and remain full-distance even when a candidate
  condition appeared. Eleven completed dense zig-zags had median traversal
  time 252.9 s and 274.4 s from point-scan initialization through return home;
  the 274.4-s interval excludes the earlier air-reference acquisition. The
  groups are unpaired and not a controlled timing experiment; total end-to-end
  correction time remains unmeasured.
- The no-GP square has a 56-mm internal perimeter and median logged time 33.82 s
  across 17 paired pre checks. It uses a different path, timer window, and
  any-positive rule, so it is not the early-stop speed baseline. The valid
  same-route comparison is shortened 80-mm GP prefixes versus full-distance
  80-mm GP scans.
- Route selection used controlled synthetic surfaces plus retrospective replay
  of five paths on 126 control/ROI raster entries from 63 coded
  subject/acquisition groups after excluding the single uncoded record. At a
  matched 200-mm prefix, perimeter-first replay gave 86.5% direction agreement
  and 1.55-mm mean evidence-weighted centroid error, compared with 81.0% and
  1.82 mm for zigzag-12.
  The confidence intervals overlap, so this is design evidence rather than a
  superiority claim. Synthetic tests also expose the trade-off that outer-in
  paths reach boundary gaps earlier but may reach central gaps later.
- The storage tree also contains earlier commissioning manifests: surrogate
  34 total (25 completed, 8 failed, 1 running) and human 22 total (12 completed,
  10 failed). The analyzed 12+12 cohort comes from final validation summaries;
  its start/inclusion rule must be frozen before submission. The 12 surrogate
  rows repeat five unique angle combinations and must not be described as 12
  independent conditions. Within the corresponding late-stage windows, two
  surrogate and four human attempts lack a comparable completed endpoint owing
  to acquisition, timeout, or safety events; they are technical completion
  failures and are not part of the paired 15-correction denominator.
- The final model was retrospectively replayed on 132 unique coded hospital
  control/ROI rasters from 70 subject/acquisition groups after excluding
  `02.10.25__control_1759400686`, the one unassigned acquisition; none
  fitted the kernel, feature scaling, uncertainty multipliers, threshold, or
  gates. The actual hospital path was a 22-line zig-zag, so deployed inset
  outer-in observations were nearest measured waveform proxies, not
  prospectively acquired route data. Across all scans, mean normalized
  off-route RMSE was 0.744 amplitude and 0.520 phase, interval coverage was
  0.960 and 0.965, and mean threshold-mask F1 was 0.475.
- The non-random, review-flagged deduplicated subset contains 79 rasters from 55
  coded subject/acquisition groups. Final-model binary accuracy was 54.4%, gap recall
  83.3%, and good-contact specificity 36.7%; dense thresholding gave 41.8%,
  100%, and 6.1%. The predicted scan-level location matched the reviewed
  local-gap region in 3/26 cases (11.5%), versus 11/26 (42.3%) for dense
  thresholding. The replay
  overlaps the 126-entry route study by 119 scan IDs, so the two counts are not
  additive. This is a mixed
  domain-shift stress test, not clinical localization evidence. Hospital data
  must remain excluded from fitting.
- The user confirms that the hospital cohort was acquired from patients
  recruited for skin-cancer measurements: `ROI` is the clinically selected
  lesion-centred region and `control` is a healthy comparison site. Neither is
  an air-gap label or model input. Young et al., *Advanced Photonics Research*
  6(6), 2400195 (2025), DOI 10.1002/adpr.202400195, supports the related
  lesion/healthy-control/volar-forearm protocol and reports an anatomically
  matched contralateral control where possible; the manuscript does not claim
  every ROI is histologically confirmed.
- The hospital case panel uses two frozen replays. T065 control is classified
  `global_gap`, with diagnostic frozen-model centroid (0.043, 7.000) mm,
  dense-threshold centroid (-1.393, 5.477) mm, and 2.093-mm separation; a
  global output commands no directional tilt. T067 ROI is the exact
  `middle_left_gap` replay success, with operational centroid (-3.815, 3.000)
  mm, dense centroid (-4.775, 3.517) mm, and 1.091-mm separation. The latter is
  an actionable retrospective prediction, not a correction performed on a
  patient.
- T065 `IMG_4129.JPEG`, `control_endoscope.jpg`, and the control raster are
  timestamp/file matched. T067 ROI endoscope and raster are file matched;
  `IMG_4146.JPEG` belongs to a subsequent control contact and appears only as
  an explicitly non-time-registered contextual side view. No T065/T067
  endoscope-to-THz calibration matrix is stored, so centroids are plotted only
  in THz coordinates and never presented as pixel-registered endoscope marks.
- Saved v3 decision-state encoding is `0=definite_good`, `1=uncertain`, and
  `2=definite_air`. Publication maps therefore use blue, gray, and orange in
  that order. The previous draft plotting code had the first two colors
  reversed; it was corrected on 2026-08-24.

## Current figure plan on 2026-08-24

- Fig. 1 is the user-supplied PicoBot setup/probe cross-section. The borescope
  is described only as an offline visual-review aid, not a GP/controller input.
- Fig. 2 is a two-lane, final-width vector workflow: the existing target-to-
  contact sequence runs left-to-right and the THz-native decision/correction
  loop returns right-to-left with an unobstructed feedback line.
- Fig. 3 is a publication rendering of one actual bed-surface validation run:
  amplitude and phase posterior means, normalized confidence half-width,
  ternary contact state, accepted direction, hard centroid, field center, and
  their offset. Unsupported cells are exposed rather than hidden.
- Fig. 4 distinguishes the 200 mm zig-zag/perimeter-first candidate replay from
  the pre-specified sparse 80 mm hardware route.
- Fig. 5 is the hospital case composite described above: clinical context,
  raw/cropped unregistered endoscope views, bed-trained `P(air-like)` fields, a
  shared 0--1 colorbar, the dense and predicted centroids, and explicit global
  hold versus local left outcomes.
- Fig. 6 is the hardware evaluation composite. IMG_2762 and IMG_2766 are now
  labelled only as representative visible-gap and complete-contact photographs;
  no timestamp pairing is claimed. The model maps are a genuine before/after
  pair from `human_airgap_validation_20260810_152307/`
  `trial_001_Sshreeya_air_gap_face`: the supported gap fraction decreases from
  0.1113 before the 1.536-degree correction to 0 after recontact. The setup
  panel is presented without emphasizing its image-processing history. The
  bottom row compares dense, full-distance sparse, and shortened scan times and
  includes all executed correction pairs.

## Important local evidence paths

- Paper: `paper_icra2027/`
- Robot workspace: `xg/picobotsuite_ws/`
- Copied live code and v3 artifact: `xg/Videos/`
- Surrogate validation: `xg2/xg/airgap_validation/`
- Human validation: `xg2/xg/human_airgap_validation/`
- Route replay: `hospital_airgap_gp/results/route_experiment/` and
  `hospital_airgap_gp/results/route_tradeoff/`
- Synthetic route study: `hospital_airgap_gp/results/synthetic_route_gp/`
- Frozen v3 hospital replay:
  `hospital_airgap_gp/results/predictive_loss_v3_hospital_replay/`
- Attached pose papers: `/home/xg/Downloads/Markerless_Pose_Estimation_and_Tracking_on_Facial_Regions_for_In_Vivo_Robot-Assisted_Terahertz_Sensing.pdf`
  and `/home/xg/Downloads/CRAS_2026___markerless_detection_abstract-1.pdf`

## Items still requiring remote records or user confirmation

1. Final remote controller commit, and confirmation that it does not supersede
   the copied CropBox implementation.
2. How the `-1.5` threshold was selected, including the dataset and protocol.
3. Confirmation that the current validation-summary inclusion window and
   failure taxonomy match the remote final protocol.
4. End-to-end time for an entire correction cycle; scan-only timing is audited.

## Manuscript state on 2026-08-29

- The public paper tells one air-gap-centered story and does not expose internal
  `v2`/`v3` names. Pose estimation is a short upstream initializer result rather
  than an equal-weight technical thread.
- The abstract is problem-and-outcome led: it motivates using the installed THz
  transceiver instead of adding contact hardware, describes contact-map-guided
  reorientation without implementation names, and reports only audited outcomes.
- The end-to-end workflow now explicitly shows RGB target selection, depth
  back-projection, local-normal pose transfer, axial contact and selected
  0--5 N force regulation, sparse THz verification, hold/correct branching, and
  retract--rotate--recontact verification.
- The final timing comparison uses all 24 pre-scans: 14 full-distance sparse
  scans (51.2 s median) and 10 genuinely shortened prefixes (35.9 s), alongside
  11 dense traversals (252.9 s). The endpoint early-stop flag is in the
  full-distance cohort because it saved no travel.
- The old square-perimeter client is described only as a THz-derived operational
  cross-check: pre-phase agreement is 16/17 and local cross-detector centroid
  disagreement is 1.11 mm for four paired local-gap cases.
- The hospital route and model studies are explicitly overlapping analyses:
  119 scan IDs occur in both the 126-entry route replay and the 132-raster
  replay; counts are not additive. The predicted scan-level location matches
  the manually reviewed local-gap region in 3/26 cases, versus 11/26 for the
  full-raster dense-threshold rule.
- Fig. 5 presents the T065 global/non-actionable and T067 local/actionable
  hospital replays without claiming endoscope--THz registration or in-patient
  physical correction.
- Fig. 6 uses representative contact photographs and a separate, internally
  matched successful facial correction pair with $a=0.111$ before correction
  and $a=0$ after recontact. It includes a shared contact/uncertain/air colorbar
  and reports all 15 executed corrections.
- `markerless workflow.png` remains excluded because its small labels and old
  CropBox expression conflict with the copied implementation; its supported
  content was distilled into the upper lane of Fig. 2.
- The manuscript uses `Experiments and Validation`: route/model choices are
  explicitly development evidence, followed by separate bed validation,
  hospital domain-shift testing, and two-volunteer human validation. The
  compiled draft is ten pages including references. Moving the two wide
  validation figures before their explanatory text removed the float-only pages;
  page reduction is deferred until the remote threshold record and substantive
  wording are stable.
- Lab work is reported under BSREC 26/23-24 with informed consent. Hospital
  data are reported under the TERABOTICS HRA/HCRW approval, IRAS 270335, with
  patient consent before measurement.
- Archived correction sessions used gradient caps of 4--7.5 degrees,
  centroid-fallback caps of 2--5 degrees, and cumulative caps of 6--12 degrees;
  all used at most two rounds. The final configured policy is 1--6 degrees,
  centroid at most 4 degrees, and 10 degrees cumulative.
