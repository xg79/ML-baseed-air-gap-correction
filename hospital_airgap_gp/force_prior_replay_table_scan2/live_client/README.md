# Force-Prior Live Client (Supervised Test Build)

## Executive Summary

- This is an isolated client. It does not overwrite the root
  `air_gap_client.py` or `air_gap_client_original.py`.
- Every `/main1` request actively attempts to build a force prior. The default
  input is `/cartesian_wrench_tool_biased/wrench/force`.
- The first robot test uses a more conservative force setting:
  `AIRGAP_FORCE_PRIOR_STRENGTH=0.05`, XY SNR `>=2.5`, and direction
  concentration `>=0.92`. A failed gate falls back to THz-only and the normal
  scan continues; it does not block or shorten the route.
- Acquisition is ordered as **air reference -> new force-confirmed contact ->
  stage scan**. The route cannot start before a post-reference Fz contact.
- THz inference uses separate fixed-kernel amplitude and phase GPs. It does not
  use severity.
- The GP still predicts the full `[-11,11] mm` field, but the live 4 mm-pitch
  outer-in route skips the outermost 4 mm ring. It starts on `[-7,7] mm` and
  has an axis-aligned measured length of `80 mm`. The unmeasured center-to-start
  transfer is `9.90 mm`, so post-reference commanded travel is `89.90 mm`.
- The stage waits `0.25 s` after reaching the route start and after each true
  direction-changing corner; it does not wait between samples on a straight.
- The live figure runs in a spawn-isolated Matplotlib process. It shows prior
  status, inferred force direction, decision uncertainty, and continuous
  amplitude/phase `beta * latent_std` maps without blocking stage polling or
  the `/main1` HTTP request.
- After a scan, the final result remains visible and responsive. It closes when
  the operator closes the window, the next scan starts, or the client exits.
- Stopping is monitor-only. **No code path in this build interrupts the stage**;
  every request completes all `80 mm`.
- This is a supervised hardware-test build. The default is now the v3
  predictive-loss kernel requested for deployment. On the same 32 seen scans,
  v3 reduced off-route amplitude/phase RMSE by `20.5%/23.7%` versus v2, but
  reduced the final original-client mask F1 from `0.804` to `0.702` and missed
  representative 3-5% area gaps. It has not been independently validated and
  is not approved for autonomous correction or early stopping.

## Files

- `air_gap_client_force_prior.py`: HTTP service, stage/THz bridge, route, and UI.
- `amplitude_phase_model.py`: force extraction, directional mean, two GPs, and bounds.
- `amplitude_phase_force_prior_v1.json`: fixed model and monitor parameters.
- `amplitude_phase_force_prior_v2.json`: all-32 four-direction candidate for
  rollback and supervised A/B tests.
- `amplitude_phase_predictive_loss_v3.json`: deployed predictive-loss kernel;
  known to smooth some small threshold-level gaps into good-contact outputs.
- `air_gap_client_force_prior.env.example`: editable robot configuration.
- `requirements_live_client.txt`: non-ROS Python dependencies.

## Launch

Use the ROS1 installation for `rospy` and `rostopic`; do not install them with pip.

```bash
cd /path/to/live_client
python3 -m pip install -r requirements_live_client.txt
source /opt/ros/noetic/setup.bash
set -a
source ./air_gap_client_force_prior.env.example
set +a
python3 air_gap_client_force_prior.py --enable-stage
```

The code and GUI default to v3. To make the selected artifact explicit when
launching from another directory, set:

```bash
export AIRGAP_MODEL_ARTIFACT="$PWD/amplitude_phase_predictive_loss_v3.json"
export AIRGAP_ENABLE_FORCE_PRIOR=1
export AIRGAP_FORCE_PRIOR_STRENGTH=0.05
export AIRGAP_FORCE_MIN_XY_SNR=2.5
export AIRGAP_FORCE_MIN_DIRECTION_CONCENTRATION=0.92
```

Keep early-stop execution disabled. Begin with supervised, low-motion tests and
retain v2 as the rollback model, especially when testing small visible gaps.

Do not lower the default `XY SNR=2.5` or direction-concentration `0.92` gates
to make force activate more often. Strength controls how much a valid force
direction changes the GP mean; quality gates control whether that direction is
credible. With fallback enabled, a rejected direction still completes the full
THz route normally.

If an existing virtual environment reports
`ModuleNotFoundError: No module named 'yaml'`, install the distribution named
`PyYAML` (not `yaml`):

```bash
python3 -m pip install PyYAML rospkg catkin_pkg
```

These are ROS1 Python-tooling dependencies, not GP model dependencies. A
subsequent `No module named 'rospkg'` means that the venv can see Noetic's
`rospy/rostopic` path but not their system-Python dependencies; the command
above installs the three dependencies required here into the venv.

`--enable-stage` is the explicit movement interlock. Without it, force and
service checks work but `/main1` cannot move the stage. Add `--builtin-http` if
the target Flask installation is problematic.

Before contact, check:

```bash
curl http://127.0.0.1:5000/health
curl http://127.0.0.1:5000/force_status
```

Expected force status: `ros_subscriber_started=true`, an increasing
`sample_count`, a near-zero `latest_sample_age_s`, and the expected
`resolved_topic`/`message_type`.

The configured name may be either a real ROS topic or a `rostopic` field path.
For example, `/cartesian_wrench_tool_biased/wrench/force` can resolve to a
`WrenchStamped /cartesian_wrench_tool_biased` publisher and extract
`wrench.force.{x,y,z}`. Direct `Vector3` and `Vector3Stamped` publishers are
also supported.

## Operating Sequence

1. Start ROS master, the force publisher, and this client while the probe is in
   air. Verify `/force_status` is receiving fresh samples.
2. Keep the probe in air and call `GET` or `POST /main1` (the GUI Fetch action).
3. The client initializes the hardware, keeps the stage at `(0,0)`, and captures
   `ref_start`. The terminal prints `[REFERENCE] Air reference captured`.
4. Only after that message, move the probe into contact and maintain the PID
   contact force. The default contact-wait timeout is 60 s.
5. The detector accepts only a first-touch timestamp later than completion of
   the reference. It extracts XY direction `0.02-0.15 s` after first touch,
   before the later PID overshoot.
6. The route starts only after relative Fz remains above `1 N` for `0.1 s`.
   The plot then reports `FORCE PRIOR ACTIVE`,
   or `THZ-ONLY FALLBACK` if contact exists but its XY direction fails quality
   gates. The complete route then returns the centroid.

If no credible new Fz contact is found before
`AIRGAP_CONTACT_WAIT_TIMEOUT_S`, `/main1` returns an error and **the stage never
moves to the route start**. A contact from before Fetch cannot satisfy this
gate. This differs from a low-quality XY direction: that case still scans using
the fixed-training-mean THz-only GPs.

## Coordinate Frames

The original client does not classify or plot raw stage coordinates. For every
reported stage point `s=(x_stage,y_stage)`, it stores:

```text
x_thz = -y_stage
y_thz = -x_stage
```

The table_scan/table_scan2 surfaces used to tune these GPs already use this THz
front-view frame (`+X` right and `+Y` up). This live client now applies the same
transform before GP conditioning, centroid calculation, direction naming, and
plotting. Stage commands and route-safety checks remain in the raw stage frame.

For backward compatibility, the `/main1` robot output remains exactly the
original-client formula:

```text
x_output = -y_thz =  x_stage
y_output =  x_thz = -y_stage
```

The response exposes `thz_x_mm/thz_y_mm`, `stage_x_mm/stage_y_mm`, and final
`x_mm/y_mm` simultaneously. Swapping the legacy client pair gives the physical
gap location in the robot-plane frame:

```text
x_robot =  x_thz   (right is +X)
y_robot = -y_thz   (down is +Y)
```

The 2026-08-06 robot test showed that the downstream orientation controller
moves opposite to this input vector. The bridge therefore keeps Swap X/Y and
inverts both axes for the **controller command**. This is an empirical actuator
sign correction, not a change to the plotted gap location. The GUI fixes these
settings and publishes each command once.

## Force Prior

The detector first finds a small Fz departure from the post-reference baseline
that persists for `0.05 s`. The lateral response used for direction is:

```text
Delta F = median(F_first-touch+0.02:0.15s)
          - median(F_first-touch-0.25:-0.05s)
```

The default sensor-to-THz transform is `diag(1,-1)`. The force sensor measures
the surface reaction, so normalized transformed XY already points toward the
inferred gap side; the calibrated gap-direction sign is `+1`.
Absolute force is not mapped to severity and is used only for baseline-relative
XY SNR gating.

For feature `f`, force changes the deterministic GP mean:

```text
m_f(q) = mu_f + alpha * s_f * (r_force(q) - 0.5)
```

`r_force` rises from zero on the contact side to one on the inferred gap side,
`alpha=1`, `s_A=-0.171636`, and `s_P=-0.772117`. Online THz observations then
condition the residual around this mean. The force mean changes posterior means
but does not itself reduce latent GP standard deviation.

The contact gate additionally requires relative Fz to remain above `1 N` for
`0.1 s`, an Fz derivative robust score `>=6.0`, fresh force messages, and an
onset after the air reference. The 1 N rule matched scan3's recorded controller
state within `22.1 ms` for all eight bags. The derivative score rejects noise;
it is not an air-gap severity threshold. If this contact gate fails, scanning
does not start.

For scan3's physical `-Y` tilts, the inferred gap had positive THz-Y in all
eight bags. At 14 and 18 degrees, mean alignment with expected `+Y` was `+0.813`
with the default Y inversion and `-0.813` without it. This supports keeping
`diag(1,-1)` for the next supervised run, but does not replace calibration with
real `+X/-X/+Y/-Y` tilts.

After contact is confirmed, directional-prior gates are XY SNR `>=2.0` and
directional concentration `>=0.90`; contact age must remain `<=5 s` and the
latest force-message wall-clock age `<=0.5 s`. An XY direction failure selects
the fixed-training-mean THz-only model without failing the scan. SNR establishes
directional consistency, not that the force direction is a true actionable gap.

## GPs and Uncertainty

Both kernels are isotropic Matérn-5/2:

| Feature | length scale | signal std | noise std | target mean/std | beta |
|---|---:|---:|---:|---:|---:|
| amplitude log error | 5.809 mm | 1.659 | 0.277 | -1.639 / 1.011 | 1.824 |
| phase log error | 5.927 mm | 1.121 | 0.340 | -1.502 / 1.216 | 2.099 |

The original-client rule remains:

```text
air = amplitude <= -1.5 OR phase <= -1.5
L_f = mean_f - beta_f * latent_std_f
U_f = mean_f + beta_f * latent_std_f
```

A point is definite air when `U_A<=-1.5 OR U_P<=-1.5`, definite good when
`L_A>-1.5 AND L_P>-1.5`, and uncertain otherwise. The four panels use the THz
front-view frame and show the route/prior arrow, the decision map and centroid, continuous
amplitude `beta*std`, and continuous phase `beta*std`.

Only query cells within the `1.5 mm` radius of the acquired path prefix are
assessed. Uncovered cells are displayed as uncertain but are excluded from the
air-area, centroid, and stop-monitor calculations. A robot centroid additionally
requires at least five directly measured air-like samples and at least `5%`
absolute-threshold air area inside that acquired footprint. Otherwise the result
is explicitly `good_contact` and all centroid coordinates are `null`.

GP updates target every `0.5 mm` and run off the stage-polling thread. On a slow
computer, stale intermediate frames are skipped rather than pausing movement.
The isolated Qt plot pumps its event loop without `plt.pause()`, so redraws do
not repeatedly take focus from the robot-control GUI. When the bridge reports
`data ready`, the GUI raises the Publish button; `Ctrl+P` is also available.

## Stop Monitor (Never Executed)

After at least `40 mm`, the provisional monitor reports `WOULD STOP` after two
consecutive updates whose **covered-footprint uncertain fraction** is at most
`0.5`. This is the fraction of covered cells whose amplitude/phase confidence
bounds cannot yet prove either good contact or air; it is not the fraction of
the complete plane that has been scanned. Saved output always reports
`early_stopped=false`; stopping remains deliberately disabled.

The `0.5` threshold is permissive and not independently validated. It must be
frozen from time/distance versus centroid error, miss rate, good-contact false
action rate, and robot-correction-success trade-off curves. For supervised
experiments it can be overridden without editing code via
`AIRGAP_COVERED_UNCERTAINTY_THRESHOLD`.

## Interface and Saved Data

`/main1` preserves metre-valued `x` and `y`. The original client first stored
stage coordinates as `(-y_stage,-x_stage)` and then returned
`(-centroid_y,centroid_x)`. The HTTP output of both clients is therefore:

```text
x_client =  x_stage = -y_thz
y_client = -y_stage =  x_thz
```

Swap X/Y first recovers the physical robot-plane gap location:

```text
x_robot = y_client =  x_thz
y_robot = x_client = -y_thz
```

The downstream controller was observed to actuate opposite to that vector, so
the value published on `/thz_gap_point` is now the sign-corrected command:

```text
x_command = -x_robot = -x_thz
y_command = -y_robot =  y_thz
publish_repeats = 1
```

The response also includes THz, stage, and output coordinates, force status/SNR,
uncertainty, contact wait time, acquisition sequence, full-route distance, and
output paths. Each request saves NPZ and PNG files. The NPZ contains waveforms,
THz `coords`, raw `stage_coords`, both route frames, features, GP posteriors and
bounds, decision state, force diagnostics, and every monitor update.

## Current Training Status

Changing the route does not retrain the model artifact. The current artifact
retains the earlier amplitude and phase parameters. `scan3_x` has been
interpolated and exported as route-only amplitude/phase observations on the
`[-7,7] mm` route, but no new kernel was fitted. Final tuning waits for the
remaining physical directions and will fit two kernels only on route samples;
severity is not a training input. The skipped outer band remains in the GP
query field and should show higher uncertainty because it is unobserved. With
an approximately 3 mm spot, a route centred at `+/-7 mm` reaches only about
`+/-8.5 mm` geometrically, leaving roughly 2.5 mm at each field edge without
direct coverage. This is an intentional experiment, not yet a validated
replacement for perimeter measurements.

## Confirm Before Hardware Use

1. Check `rostopic type /cartesian_wrench_tool_biased/wrench/force` and one
   message to verify that the resolved value is XYZ force.
2. Use known +X and +Y tilts to verify `diag(1,-1)` and the calibrated `+1` sign.
3. Call `/main1` in air, confirm the reference-complete terminal message, then
   verify that contact produces a dominant negative Fz slope.
4. Confirm that the robot consumer accepts `x=null,y=null` on good contact.
5. Supervise the first runs while observing the probe, stage, force arrow, and
   final centroid together.
6. Place a visible target at one known side and verify both levels: THz right is
   physical robot-plane `+X`, the compensated command is `-X`, and the net
   controller motion must move the probe toward the right-side gap.
