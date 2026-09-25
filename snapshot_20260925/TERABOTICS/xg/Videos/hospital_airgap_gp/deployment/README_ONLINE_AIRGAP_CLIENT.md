# Online Air-Gap Client

## Deployment status

This is a research deployment client for a supervised physical test. The GP
was evaluated by retrospective hospital-scan replay using a rule-derived THz
severity reference. It has not been validated as an autonomous robot
controller or against robot correction outcomes.

There is no fitted GP weight file to export. The deployed artifact is
`online_severity_gp_v1.json`, which contains the fixed Matérn-5/2 kernel,
feature, route, and decision settings. Every live scan conditions a new GP
posterior on the severity values measured during that scan.

## Files

- `../../air_gap_client.py`: modified legacy-compatible client
- `online_severity_gp_v1.json`: versioned model/configuration artifact
- `air_gap_client.env.example`: hardware and scan settings

The client preserves `GET /main1` and the legacy response keys `x` and `y` in
metres. It also returns millimetre coordinates, confidence information, route
distance, and the saved raw-data and diagnostic-plot paths.

Plotting is enabled by default. The live four-panel figure shows the planned
and measured route, measured severity, GP severity mean, gap probability, and
the current predicted centroid. A PNG is saved beside every successful NPZ.
If no graphical display is available, disable the live window while retaining
the saved figure with `AIRGAP_ENABLE_LIVE_PLOT=0`.

## Route

The default route is a continuous rectangular spiral from the outer boundary
to the centre:

- scan bounds: `[-11, 11] mm` in x and y
- pitch: `2.0 mm`
- total planned path: approximately `287.4 mm`
- GP checkpoints: every `50 mm` and at route completion
- query-grid spacing: `0.5 mm`

The pitch matches the overlap of a 12-pass zigzag over a 22 mm field. The
stage never jumps between non-adjacent scan regions. It stops only at spiral
turns and GP checkpoints because the current stage server exposes no verified
in-motion stop endpoint.

## First physical test

1. Verify the physical emergency stop, probe clearance, stage coordinate
   origin, and the configured software limits before starting the service.
2. Verify that the Windows server provides `/init`, `/move`, `/position`,
   `/pulse`, and `/time_axis`, and permits position/pulse requests while a move
   request is active.
3. Install the client dependencies in the deployment Python environment:

   ```bash
   python -m pip install numpy requests flask matplotlib
   ```

4. Start with full-route acquisition and no early stopping:

   ```bash
   export AIRGAP_ENABLE_STAGE=1
   export AIRGAP_ENABLE_EARLY_STOP=0
   export AIRGAP_ENABLE_PLOTTING=1
   export AIRGAP_ENABLE_LIVE_PLOT=1
   export AIRGAP_STAGE_SERVER_URL=http://192.170.10.10:5000
   export AIRGAP_OUTPUT_DIR=/home/picobothz/Videos/test/airgap_runs
   python air_gap_client.py
   ```

5. Check the service before triggering motion:

   ```bash
   curl http://127.0.0.1:5000/health
   ```

6. Trigger one supervised scan using the existing robot call or:

   ```bash
   curl http://127.0.0.1:5000/main1
   ```

Do not enable `AIRGAP_ENABLE_EARLY_STOP=1` until the full-route trajectory,
live waveform orientation, reference acquisition, saved coordinates, and
returned point have been checked against a visible air gap. Early stopping is
implemented, but its current evidence is retrospective rather than a physical
prospective validation.

## Response

For a detected region, the response includes the GP probability-weighted
centroid:

```json
{
  "x": 0.0062,
  "y": -0.0041,
  "x_mm": 6.2,
  "y_mm": -4.1,
  "air_gap_detected": true,
  "actionable_direction": true,
  "direction": "right",
  "maximum_gap_probability": 0.98,
  "early_stopped": false,
  "plot_file": "/path/to/airgap_spiral_timestamp_diagnostic.png"
}
```

`x` and `y` remain in metres for the legacy robot integration. When the model
reports good contact, `x` and `y` are `null`; the robot caller must not execute
a correction in that case. `unclear_center` and `global` are reported
explicitly and should not be treated as ordinary directional corrections.

## Data saved for every successful scan

The output NPZ contains:

- measured coordinates and raw waveforms
- start reference and time axis
- amplitude log-RMSE, phase log-RMSE, and measured severity
- planned spiral vertices
- final GP mean, standard deviation, and exceedance-probability maps
- all checkpoint decisions and runtime/model configuration
- a four-panel diagnostic PNG beside the NPZ

The returned point is a model-derived centroid, not a directly measured gap
boundary and not a validated robot target. Keep the physical test supervised
and preserve the saved NPZ so the prospective result can be compared with the
visible gap and the completed dense reference scan.
