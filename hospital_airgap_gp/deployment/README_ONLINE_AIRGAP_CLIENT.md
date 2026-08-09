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
- `FORCE_PRIOR_SETUP_ZH.md`: optional six-axis force spatial-prior design

The client preserves `GET /main1` and the legacy response keys `x` and `y` in
metres. It also preserves the original robot-frame conversion
`(output_x, output_y) = (stage_x, -stage_y)`. Set
`AIRGAP_OUTPUT_COORDINATE_TRANSFORM=identity` only after checking the robot
frame. The response also includes the unmodified `stage_x_mm` and
`stage_y_mm`, confidence information, route distance, and saved paths.

Plotting is enabled by default. The live four-panel figure shows the planned
and measured route, measured severity, GP severity mean, gap probability, and
the current predicted centroid. A PNG is saved beside every successful NPZ.
If no graphical display is available, disable the live window while retaining
the saved figure with `AIRGAP_ENABLE_LIVE_PLOT=0`.

## Route

The default route is a continuous rectangular spiral from the outer boundary
to the centre:

- scan bounds: `[-11, 11] mm` in x and y
- default pitch: `4.0 mm`
- total planned path: approximately `168.0 mm`
- GP checkpoints: every `50 mm` and at route completion
- query-grid spacing: `0.5 mm`

The 4 mm default is a deliberately sparse GP experiment. With the approximately
3 mm THz spot, it is not full nominal coverage: adjacent tracks leave about a
1 mm unsampled strip. Set `AIRGAP_SPIRAL_PITCH_MM=2.0` for the full-coverage
reference route. The equivalent explicit option is `--spiral-pitch-mm`; the
plot title, startup log, and `/health` response report the value actually
loaded by the running process. The stage never jumps between non-adjacent scan
regions.
For the existing 22 mm field, retain scan bounds `[-11, 11] mm`; the route then
starts at stage coordinate `(-11, +11)`. A reported mechanical range of
`[-15, 15] mm` does not require enlarging the scan field. Software limits of
`[-14.5, 14.5] mm` retain a small mechanical margin while keeping the planned
route consistent with the hospital-data domain.

## First physical test

1. Verify the physical emergency stop, probe clearance, stage coordinate
   origin, and the configured software limits before starting the service.
2. Verify that the separate Windows server provides `/init`, `/move`, `/position`,
   `/pulse`, and `/time_axis`, and permits position/pulse requests while a move
   request is active.
   The Linux air-gap service and Windows hardware service both use port 5000,
   but they run on different hosts. This file provides `/main1`; it does not
   replace the Windows hardware server.
3. Install the required dependencies in the deployment Python environment.
   Flask is optional because the client automatically falls back to Python's
   built-in HTTP server:

   ```bash
   python -m pip install numpy requests matplotlib
   ```

4. Start with full-route acquisition and no early stopping:

   ```bash
   export AIRGAP_ENABLE_STAGE=1
   export AIRGAP_ENABLE_EARLY_STOP=0
   export AIRGAP_ENABLE_PLOTTING=1
   export AIRGAP_ENABLE_LIVE_PLOT=1
   export AIRGAP_STAGE_SERVER_URL=http://192.170.10.10:5000
   export AIRGAP_OUTPUT_DIR=/home/picobothz/Videos/test/airgap_runs
   python air_gap_client.py --enable-stage
   ```

5. Check the service before triggering motion:

   ```bash
   curl http://127.0.0.1:5000/health
   curl http://127.0.0.1:5000/stage_connection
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

If `/health` works but `/stage_connection` returns `502`, the Linux service is
running and the failure is between this client and the Windows hardware
server. Start the Windows server, check its current `ipconfig` address, verify
that it binds to `0.0.0.0:5000`, and update `AIRGAP_STAGE_SERVER_URL`.

The legacy client ignored every `/init` error. This client instead waits two
seconds after initialization and, if `/init` returns an error, performs
read-only checks of `/position`, `/pulse`, and `/time_axis`. It continues only
when all three are valid, which supports a Windows server whose devices are
already initialized without hiding a real hardware failure. Set
`AIRGAP_ALLOW_READY_INIT_FALLBACK=0` for strict `/init` handling. When both
initialization and readiness fail, the `/main1` error includes the Windows
response body and the readiness failure.

## Data saved for every successful scan

The output NPZ contains:

- measured coordinates and raw waveforms
- start reference and time axis
- amplitude log-RMSE, phase log-RMSE, and measured severity
- planned spiral vertices
- final GP mean, standard deviation, and exceedance-probability maps
- the GP prior mean map and prior-function identifier
- all checkpoint decisions and runtime/model configuration
- a four-panel diagnostic PNG beside the NPZ

The returned point is a model-derived centroid, not a directly measured gap
boundary and not a validated robot target. Keep the physical test supervised
and preserve the saved NPZ so the prospective result can be compared with the
visible gap and the completed dense reference scan.

The client rejects a reported measurement coordinate when it is more than
`AIRGAP_ROUTE_SAMPLE_TOLERANCE_MM` (default `0.75 mm`) from the currently
commanded straight route segment. This protects the plot and GP posterior from
transient `/position` values such as `(0, 0)`. The response and NPZ report
`rejected_coordinate_count`; repeated off-route readings stop the scan instead
of hiding a persistent stage-position fault.
