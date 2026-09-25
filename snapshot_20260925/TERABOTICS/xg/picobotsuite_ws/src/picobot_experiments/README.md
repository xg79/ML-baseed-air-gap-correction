# PicoBot angle/force/THz experiments

The original angle sweep remains isolated in this package. The paired Air Gap
validation workflow additionally uses small ROS automation/status interfaces
added to the Air Gap Control Panel, THz bridge, and trained Air Gap client; it
still calls the same GUI force-control and safe-Publish functions used by the
buttons.

Each trial moves to the lifted pose at its configured tool-local rotation and
waits `pose_timeout_s` (8 seconds) for robot motion. It then starts the
bag/recording anchor so the bias process is captured, performs the
GUI-equivalent force bias, records a pre-force pose and biased-wrench reference,
enables force control, confirms contact, and holds that contact for
`server_start_delay_s`. Only then does it connect to and initialize the remote
THz/stage server, record the THz reference and stationary point measurement,
and perform the M30XY image scan. The bag and compressed THz file share the same
trial name.

`sweep/angles_deg` defines the angle list. `sweep/rotation_axis` selects `x`,
`y`, `z`, or an arbitrary `{x, y, z}` vector; it is normalized and applied in
the reference tool-local frame. For example:

```yaml
sweep:
  angles_deg: [0, 2, 4, 6, 8, 10, 14, 18]
  rotation_axis: x
  rotation_axis_frame: tool_local
```

Hardware execution is now the default. An optional dry run remains available
by passing it explicitly:

```bash
roslaunch picobot_experiments angle_force_thz_sweep.launch dry_run:=true
```

After inspecting every printed pose and stage coordinate, test only zero
degrees:

```bash
roslaunch picobot_experiments angle_force_thz_sweep.launch \
  dry_run:=false single_angle_deg:=0
```

The Flask stage/THz server used by `air_gap_client_original.py` must already be
running on the other PC. Force control is deliberately local: the experiment launches the same
`picobot_control/launch/force_controller.launch` used by the `picobot_gui`
Force Controller button, applies the same dynamic-reconfigure settings, and
stops it with the same terminate/join lifecycle. PicoComs and TARP are not used.

Robot motion, wrench processing, trajectory generation, RealSense, and normal
estimation must already be enabled. Do not also enable the GUI Force Controller
or GUI recorder while this experiment owns those processes.

Per angle, the acquisition order is final robot pose, eight-second motion
dwell, rosbag/recording anchor, local force bias, pre-force ROS pose/wrench
reference, local force control, confirmed probe contact, a six-second settling
period with no server connection, remote `/init`, a contact-conditioned THz
`/pulse` reference, a timed stationary sequence of `/pulse` requests, and a
moving scan using `/move`, `/position`, and `/pulse` like the supplied client.

Contact is confirmed from `/cartesian_wrench_tool_biased`, using
`abs(wrench.force.z)`. A new contact must first have a post-start unloaded
sample at or below `contact_release_threshold_N` (currently 0.3 N), then remain
at or above `contact_threshold_N` (currently 1.0 N) for
`contact_confirm_duration_s` (currently 0.1 s). This prevents a force value
left over from the preceding contact from starting a new measurement.

The force-controller travel guard is configurable as `force/maximum_travel_m`.
It defaults to 0.12 m; setting it to zero explicitly disables the guard. The
12 cm default replaces the former hard-coded 6 cm bound without removing the
safety limit.

The experiment recorder closes its bag automatically
`recording/stop_after_contact_s` after confirmed contact (currently 10 s).
Closing the bag does not stop force control, THz acquisition, stage motion, or
the angle sweep; it only stops further high-volume ROS recording and leaves a
valid indexed bag on disk. Validation starts this bag after the in-air THz
reference and immediately before bias, so remote initialization time is not
recorded. A separate `recording/maximum_duration_s` hard limit (45 s by
default) closes the bag even if a contact notification is lost or contact is
never reached. The recorder watches the dedicated latched
`/experiment/contact_confirmed` topic as well as the legacy text marker.

The scan path is copied from PicoComs: it alternates X between `xmin_mm` and
`xmax_mm` while increasing Y by `step_mm` (`dy`) at each node. It does not use
the supplied square-check path. As in PicoComs, the stage first reaches path
node 0 without taking image pulses; image acquisition starts while travelling
to node 1. Each later leg confirms the preceding target and uses the configured
`turn_settle_s` windows before and after commanding the next leg. The Flask API
has no separate stage-stop endpoint, so target confirmation and settling replace
PicoComs' direct channel `Stop()` call.

The physical stage can be at any leftover position before the client connects.
Immediately after initialization, the first commanded target is home `(0, 0)`,
and the reference pulse is not taken until `/position` confirms that target.
After every successful image acquisition, the stage is again commanded to
`(0, 0)` and the trial is not marked complete until home is confirmed. The
dedicated `home_timeout_s` setting defaults to 60 seconds; `initial_home_*` and
`return_home_*` status events expose both waits, and their completion timestamps
are stored in the NPZ.

An HTTP stage/THz error no longer terminates the angle sweep. The current force
controller and bag recorder are stopped with their normal GUI-equivalent
shutdown paths, the incomplete NPZ is retained, and the same angle is attempted
again after `stage_retry_interval_s`. The retry calls `/init` again when
`initialize_devices` is enabled, allowing time to reconnect/restart the remote
stage server. `stage_retry_limit: -1` means retry indefinitely; set it to a
non-negative number to cap retries. Each retry uses a new timestamped trial name.

The reference pulse is written to a partial NPZ after force contact and remote
initialization. The point and image results are added as they complete; the
final NPZ also contains every image pulse timestamp and the ROS start-anchor
timestamp written to the bag.

The NPZ preserves each waveform-to-stage-coordinate pairing and records a local
wall-clock timestamp for every requested point and image pulse.

With `thz/live_visualization: true`, the scan opens the original-style
Matplotlib display: probe boundary, requested path, and current target are shown
during motion. At completion it reuses `THz_processing` from the supplied
`air_gap_client_original.py` to overlay the air-gap classification, largest
cluster, and centroid. The final plot is also saved beside the data as
`<trial>_thz_visualization.png`.

Contact-centred bag clips can be created without changing the source bags:

```bash
rosrun picobot_experiments extract_contact_window.py \
  /home/picobothz/Recordings/angle_sweep \
  --before 2 --after 6
```

The contact time normally comes from the recorded `force_contact_settling`
status and is checked against the first `|biased Fz| >= 1.0 N` sample. For an
older bag missing that early status, the tool falls back to the recorded server
start/reference time minus `server_start_delay_s`, then to the force threshold.
Outputs go to `contact_windows/`; each new bag has a JSON sidecar documenting
the detection method, exact timestamps, requested/actual window, and topic
message counts.

To remove every non-force field/topic from those clips and retain only original
and biased `Fx, Fy, Fz` as `geometry_msgs/Vector3Stamped`:

```bash
rosrun picobot_experiments extract_force_xyz.py \
  /home/picobothz/Recordings/angle_sweep/contact_windows \
  --output-directory /home/picobothz/Recordings/angle_sweep/force_xyz_only
```

The resulting bags contain only `/force_xyz/original` (from
`/cartesian_wrench_tool`) and `/force_xyz/biased` (from
`/cartesian_wrench_tool_biased`). Torque and all other experiment topics are
discarded from the derived bags.

## Paired Air Gap correction validation

`airgap_validation_sweep.launch` is the paired, paper-analysis workflow. It
reuses the motion, force safety, stage retry, point measurement, and min/max-X
zigzag full scan above, while adding the trained Air Gap detector and the Air
Gap Control Panel's exact safe-Publish operation.

The default random plan contains six tool-local XY angle pairs. Both axis
magnitudes are between 5 and 14 degrees, signs are stratified across all four
quadrants, and `validation/random_angles/seed` makes the plan reproducible. Set
`validation/angle_pairs_deg` to an explicit list when exact angles are needed.

For every pair, the order is:

1. Move to reference clearance, then apply the configured XY rotation.
2. Request the Air Gap scan while force control is OFF; the client homes the
   stage and captures the in-air THz reference.
3. Bias at that lifted pose, start force control through
   `/picobot_gui/set_force_controller`, wait for the Air Gap client itself to
   confirm the post-reference contact, wait the configured six-second
   contact-settle period, and complete the trained spiral/GP Air Gap scan.
4. Keep contact and run `client_original`'s square perimeter with its original
   non-GP red/green classifier. It reuses the phase's in-air reference and is
   an independent baseline, not a dense Z raster.
5. Ask the Air Gap Control Panel to execute the same safe Publish stop,
   20 mm retract, and cached-rotation steps. For validation only, force restart
   is deferred so the corrected probe stays at this already-lifted pose.
6. Reuse that single Publish lift for the next in-air reference, bias, start
   ordinary tool-Z force control, wait for a new client-confirmed contact, and
   repeat the trained Air Gap scan. There is no second retract between Publish
   and this reference. If a reliable residual gap improved after the first
   correction, one further bounded correction/re-detection round is allowed
   when the measured Air Gap keeps improving.

The final soft-bed policy performs at most two smart steps, caps their combined
angle at 10 degrees, and stops on `good_contact`, a policy hold, or insufficient
improvement. `good_contact` is the control objective; a soft bed may conform to
a small probe tilt, so reference-horizontal error is analysis metadata rather
than a reason to keep rotating. Every GP phase is immediately followed by the
same no-GP square scan when `run_legacy_square_scan=true`.

Before a hardware run, start `picobot_GUI` and leave the Air Gap Control Panel
open. Leave the Force Controller OFF; the validation node owns its ON/OFF
requests through the GUI service. Hardware execution is the default:

```bash
roslaunch picobot_experiments airgap_validation_sweep.launch
```

The robot first reaches the lifted random-angle target. Validation then sends
`/air_gap_control_panel/start_request`, which invokes the exact same Panel
method as its `Start THz Node + Client` button; no local button click is needed.
It waits at the lifted pose until the local client health endpoint on
`127.0.0.1:5000` and the panel/bridge topics appear. A stopped client therefore
does not terminate the launch: the start request is repeated and the current
attempt resumes automatically after recovery. The separate stage/THz server
on the other PC remains operator-managed.

Once ready, validation sends `/air_gap_control_panel/fetch_request`; the Panel
then runs the exact same `fetch_thz()` method as `Fetch THz & Air-gap Point
Data`. The client homes the stage, takes the in-air reference, and reports
`waiting_for_contact`. Only after that report does validation bias and enable
the GUI force controller. Therefore neither Start nor Fetch requires a manual
click during a validation session.

Transient stage transport failures and HTTP 500/busy responses are retried
locally five times at 0.5-second intervals. If a trained scan or legacy square
scan still fails, the attempt is marked failed, force control and bag
recording are stopped, the probe retracts, and the same angle receives a new
attempt directory after `stage_retry_interval_s`. The default
`stage_retry_limit: -1` keeps waiting/retrying until success or operator
shutdown. Both the trained spiral and legacy square retain their configured
0.25-second corner dwell.

An optional pose-only inspection remains available when explicitly requested:

```bash
roslaunch picobot_experiments airgap_validation_sweep.launch dry_run:=true
```

Output is grouped as:

```text
airgap_xy_validation_<timestamp>/
  angle_plan.json
  trial_<index>_x<angle>_y<angle>_attempt_<n>/
    manifest.json
    pre_correction/
      force_pose_contact.bag
      airgap_detection.npz
      airgap_uncertainty.png
      airgap_result.json
      legacy_square_scan.npz
      legacy_square_scan_summary.json
      legacy_square_scan_visualization.png
    correction/correction.json
    post_correction/...
    correction_02/correction.json       # only if another step is justified
    post_correction_02/...
```

Each Air Gap NPZ now contains every monitoring frame needed to reproduce the
live display: decision state, gap probability, amplitude/phase uncertainty,
centroid, route distance, observation count, candidate-stop flags, and wall
timestamps. Raw waveforms, features, force-prior summary, model/client config,
and final GP fields remain present. Early stop requires three consecutive
confident predictions. Direction must remain unchanged; for a local
left/right/top/bottom gap the centroid must also stay within 1.5 mm. Because
remote `/move` owns a complete straight segment, the client finishes that
segment, stops before the next one, and then confirms stage home `(0,0)`. The
trigger, exact wall time, scan-relative time, segment-boundary distance, actual
scanned distance and actual saved distance/fraction are saved in the NPZ, Air
Gap JSON, manifest and summary CSV.

The live decision plot also shows a cyan confidence-aware estimator: an open circle is
the uncertainty-weighted soft centroid and the cyan line is the proposed THz
direction. This estimator fits a confidence-weighted plane to the continuous
Air Gap probability instead of treating the largest binary region's centroid
as an angle. A saturated global Air Gap is explicitly marked for a small
force-direction probe (or as requiring active probing) rather than emitting a
near-zero correction from a centre-biased centroid. Estimator features are
saved in the NPZ, Air Gap JSON, trial manifest and monitoring history.

Validation now configures the bridge to use `smart_bounded_v1` for the real
Publish. `good_contact`, low-confidence, insufficient-coverage and saturated
global results produce a logged zero-rotation hold. A reliable probability
gradient produces one tool-frame rotation whose magnitude is scaled by Air Gap
area and estimator confidence and is capped by `maximum_angle_deg` (6 degrees
by default). A confidence-weighted centroid may be used only as a stricter
4-degree fallback; force-direction/active-probe cases are never converted into
a blind one-shot correction. The exact gates, reason, roll, pitch, total angle,
target pose and timestamp are published on `/thz_bridge/correction_decision`
and saved in `correction/correction.json`. Set
`validation/publish_strategy: legacy_centroid_gain` for an explicit rollback.

Replay a saved detection interactively or export it:

```bash
rosrun picobot_experiments replay_airgap_detection.py \
  <trial>/pre_correction/airgap_detection.npz

rosrun picobot_experiments replay_airgap_detection.py \
  <trial>/pre_correction/airgap_detection.npz \
  --output <trial>/pre_correction/airgap_replay.gif
```

Create the paired validation table for analysis:

```bash
rosrun picobot_experiments summarize_airgap_validation.py \
  /home/picobothz/Recordings/airgap_validation/<session_directory>
```

The CSV includes commanded XY angles, reference-frame plane normal and slopes,
pre/post centroid and area metrics, uncertainty, force-prior status, monitored
early-stop performance, the exact smart Publish command/gates, correction
paths, and pre/post reduction columns. The
manifest retains commanded and measured robot poses so a later calibrated
plane-to-THz transform can be applied without rerunning an experiment.

Both CSV generation and the correction analysis are run automatically after a
complete validation session. The manual commands below remain useful for
rerunning analysis after code or threshold changes.

Compare the legacy and shadow estimators, including actual tool-normal labels:

```bash
rosrun picobot_experiments analyze_airgap_correction.py \
  /home/picobothz/Recordings/airgap_validation/<session_directory>
```

This creates `correction_analysis/shadow_features.csv`,
`paired_improvements.csv`, and `analysis.json`. A shadow strategy of
`probability_gradient` is directional evidence suitable for later calibration;
`force_direction_active_probe` and `active_probe_required` mean that the map is
too saturated to infer a one-shot correction safely.

## Operator-confirmed human validation

`human_airgap_validation.launch` uses the existing picobot_GUI Detection chain
without a reference pose. `target_to_base` publishes the vision target on
`/tf_array_out_dZ`; the node locks its first stable pose and the companion panel
shows an explicit `Confirm & Run`/`Reject` gate. Nothing is published to
`/cartesian_trajectory_generator/new_goal` until the matching candidate ID is
confirmed. Keep the picobot_GUI `Send Pose` checkbox OFF.

Before participant use, set the approved workspace bounds and protocol limits
in `config/human_airgap_validation.yaml`, verify the physical emergency stop,
and complete the applicable ethics, consent and supervised safety checks. Run:

```bash
roslaunch picobot_experiments human_airgap_validation.launch
```

The no-GP legacy square baseline is enabled by default. Disable it only for a
short diagnostic run with:

```bash
roslaunch picobot_experiments human_airgap_validation.launch \
  run_square_scan:=false
```

After confirmation, the script sends the locked vision pose, takes the in-air
reference, biases immediately before the GUI-owned force controller starts,
collects pre-correction data, runs the same bounded correction loop, collects
the final post-correction data, stops force control, and retracts 20 mm. A stage
failure never replays a human motion automatically; restarting a trial requires
a new pose and confirmation. Outputs are stored under
`/home/picobothz/Recordings/human_airgap_validation` with the source vision pose,
safety-gate values, operator decision, bags, Air Gap maps, correction decisions,
early-stop evidence and the paired no-GP legacy square scans in each manifest.
