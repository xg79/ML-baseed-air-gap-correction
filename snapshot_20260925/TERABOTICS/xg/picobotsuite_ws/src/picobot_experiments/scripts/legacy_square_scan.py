#!/usr/bin/env python3
"""Run the exact no-GP square check from air_gap_client_original.py.

The supplied legacy client combines a Flask server, acquisition, processing,
and plotting in one process.  Starting it beside the GP client would contend
for local port 5000.  This runner therefore imports only its square-route and
THz-processing functions while retaining the experiment package's retrying
HTTP stage transport and incremental recovery files.
"""

import argparse
import contextlib
import importlib.util
import io
import json
import math
import sys
import time
from pathlib import Path

import numpy as np


def _load_module(name, source):
    spec = importlib.util.spec_from_file_location(name, str(source))
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load {} from {}".format(name, source))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_ACQUISITION = _load_module(
    "picobot_air_gap_image_transport",
    Path(__file__).resolve().with_name("air_gap_image_measurement.py"),
)
AirGapClient = _ACQUISITION.AirGapClient
emit = _ACQUISITION.emit
move_stage_home = _ACQUISITION.move_stage_home


def _reference_scalar(saved, *names):
    for name in names:
        if name in saved.files:
            return float(saved[name])
    return float("nan")


def _json_safe_float(value):
    value = float(value)
    return value if math.isfinite(value) else None


def run_scan():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--reference-npz", required=True)
    parser.add_argument("--square-radius", type=float, default=7.0)
    parser.add_argument("--position-tolerance", type=float, default=0.001)
    parser.add_argument("--move-timeout", type=float, default=30.0)
    parser.add_argument("--home-timeout", type=float, default=60.0)
    parser.add_argument("--turn-settle", type=float, default=0.25)
    parser.add_argument("--request-retries", type=int, default=5)
    parser.add_argument("--request-retry-delay", type=float, default=0.5)
    parser.add_argument("--air-gap-processing-source", required=True)
    parser.add_argument("--probe-radius", type=float, default=12.5)
    parser.add_argument("--visualize", action="store_true")
    parser.add_argument("--visualization-hold", type=float, default=5.0)
    args = parser.parse_args()

    if args.square_radius <= 0.0:
        raise ValueError("square-radius must be positive")

    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    source = Path(args.air_gap_processing_source).expanduser().resolve()
    legacy = _load_module("air_gap_client_original_legacy", source)

    # Do not reproduce this route independently: use the supplied client's
    # exact [-R,-R] -> [-R,R] -> [R,R] -> [R,-R] -> [-R,-R] function.
    requested_path = np.asarray(
        legacy.generate_grid_coords_check(float(args.square_radius)),
        dtype=float,
    )
    if requested_path.shape != (5, 2):
        raise RuntimeError(
            "Legacy square route has unexpected shape {}".format(
                requested_path.shape
            )
        )

    reference_source = Path(args.reference_npz).expanduser().resolve()
    with np.load(str(reference_source), allow_pickle=False) as saved:
        reference = np.asarray(saved["ref_start"], dtype=float)
        time_axis = np.asarray(saved["time"], dtype=float)
        reference_start = _reference_scalar(
            saved, "reference_request_start_wall", "reference_request_start"
        )
        reference_end = _reference_scalar(
            saved, "reference_completed_wall", "reference_request_end"
        )

    client = AirGapClient(
        args.server_url,
        request_retries=args.request_retries,
        retry_delay_s=args.request_retry_delay,
    )
    initial_home_stamp = move_stage_home(
        client,
        args.position_tolerance,
        args.home_timeout,
        "legacy_square_initial_home",
    )

    measured_coords = []
    waveforms = []
    pulse_stamps = []
    request_starts = []
    request_ends = []
    scan_start = float("nan")
    scan_end = float("nan")
    return_home_stamp = float("nan")
    completed_node = -1
    confidence = np.asarray([], dtype="<U1")
    centroid = np.empty((0,), dtype=float)
    largest_cluster = np.empty((0, 2), dtype=float)

    def save_state(complete, error=""):
        np.savez_compressed(
            str(output),
            # Exact legacy-compatible acquisition keys.
            time=time_axis,
            coords=np.asarray(measured_coords, dtype=float),
            wfs=np.asarray(waveforms, dtype=float),
            ref_start=reference,
            # Explicit alignment, route, and recovery metadata.
            requested_stage_path_mm=requested_path,
            image_pulse_stamps=np.asarray(pulse_stamps, dtype=float),
            image_request_start=np.asarray(request_starts, dtype=float),
            image_request_end=np.asarray(request_ends, dtype=float),
            reference_source=str(reference_source),
            reference_request_start_wall=reference_start,
            reference_completed_wall=reference_end,
            scan_started_wall=scan_start,
            scan_completed_wall=scan_end,
            initial_home_stamp=initial_home_stamp,
            return_home_stamp=return_home_stamp,
            completed_path_node=completed_node,
            failure_error=str(error),
            acquisition_complete=int(bool(complete)),
            scan_mode="client_original_no_gp_square",
            square_radius_mm=float(args.square_radius),
            legacy_confidence_array=confidence,
            legacy_air_gap_centroid_mm=centroid,
            legacy_largest_cluster_mm=largest_cluster,
            legacy_processing_source=str(source),
        )

    save_state(False)
    emit(
        "reference_ready",
        source=str(reference_source),
        reused=True,
        stamp=time.time(),
    )
    if sys.stdin.readline().strip() != "CONTINUE":
        raise RuntimeError("Experiment did not authorize legacy square scan")

    figure = axes = pyplot = None
    if args.visualize:
        try:
            import matplotlib.pyplot as pyplot

            pyplot.ion()
            figure, axes = pyplot.subplots()
            axes.add_patch(
                pyplot.Circle(
                    (0.0, 0.0), args.probe_radius,
                    color="b", fill=False, label="Probe boundary",
                )
            )
            plotted = np.column_stack(
                (-requested_path[:, 1], -requested_path[:, 0])
            )
            axes.plot(
                plotted[:, 0], plotted[:, 1], "--o",
                linewidth=0.8, markersize=4, label="Legacy square route",
            )
            axes.set_aspect("equal", adjustable="box")
            axes.set_xlabel("X (mm)")
            axes.set_ylabel("Y (mm)")
            axes.set_title("Legacy no-GP square scan")
            axes.legend(loc="best")
            figure.canvas.draw()
            figure.canvas.flush_events()
        except Exception as exc:
            emit("visualization_error", error=str(exc), stamp=time.time())
            figure = axes = pyplot = None

    scan_start = time.time()
    emit("legacy_square_start", stamp=scan_start)
    failure = None
    try:
        # The original client samples continuously from home to its first
        # corner and along all four sides, including the closing corner.
        for index, target in enumerate(requested_path):
            if index > 0:
                time.sleep(2.0 * max(0.0, args.turn_settle))
            client.move(target[0], target[1], 0.1)
            time.sleep(max(0.0, args.turn_settle))
            deadline = time.monotonic() + args.move_timeout
            while True:
                x0, y0 = client.position()
                pulse, pulse_stamp, request_start, request_end = (
                    client.timestamped_pulse()
                )
                x1, y1 = client.position()
                measured_stage = np.asarray(
                    [(x0 + x1) / 2.0, (y0 + y1) / 2.0], dtype=float
                )
                # Preserve client_original.py: pos_save=[-stage_y,-stage_x].
                measured_coords.append(
                    [-measured_stage[1], -measured_stage[0]]
                )
                waveforms.append(pulse)
                pulse_stamps.append(pulse_stamp)
                request_starts.append(request_start)
                request_ends.append(request_end)
                if np.linalg.norm(measured_stage - target) <= (
                    args.position_tolerance
                ):
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        "Stage timed out on legacy square node {} ({:.3f}, "
                        "{:.3f})".format(index, target[0], target[1])
                    )
            completed_node = index
            save_state(False)
            emit(
                "square_node",
                index=index,
                sample_count=len(waveforms),
                x_mm=float(measured_coords[-1][0]),
                y_mm=float(measured_coords[-1][1]),
                stamp=time.time(),
            )
        scan_end = time.time()
    except Exception as exc:
        failure = exc
        scan_end = time.time()
    finally:
        try:
            return_home_stamp = move_stage_home(
                client,
                args.position_tolerance,
                args.home_timeout,
                "legacy_square_return_home",
            )
        except Exception as home_exc:
            if failure is None:
                failure = home_exc
            else:
                failure = RuntimeError(
                    "{}; return-home also failed: {}".format(failure, home_exc)
                )

    if failure is not None:
        save_state(False, "{}: {}".format(type(failure).__name__, failure))
        raise failure

    # Use the supplied threshold/DBSCAN implementation unchanged.  It has no
    # GP and supplies the independent baseline requested for validation.
    save_state(False)
    with contextlib.redirect_stdout(io.StringIO()):
        processed = legacy.THz_processing(str(output))
    confidence = np.asarray(processed.confidence_array)
    if processed.air_gap_centroid is not None:
        centroid = np.asarray(processed.air_gap_centroid, dtype=float)
    if processed.largest_cluster is not None:
        largest_cluster = np.asarray(processed.largest_cluster, dtype=float)
    save_state(True)

    air_count = int(np.count_nonzero(confidence == "r"))
    sample_count = int(confidence.size)
    summary = {
        "scan_mode": "client_original_no_gp_square",
        "data_file": str(output),
        "reference_source": str(reference_source),
        "sample_count": sample_count,
        "legacy_air_count": air_count,
        "legacy_air_fraction": (
            0.0 if sample_count == 0 else float(air_count) / sample_count
        ),
        "legacy_air_gap_detected": bool(air_count > 0),
        "legacy_air_gap_centroid_mm": (
            None if centroid.size == 0 else centroid.tolist()
        ),
        "scan_started_wall": _json_safe_float(scan_start),
        "scan_completed_wall": _json_safe_float(scan_end),
        "scan_duration_s": _json_safe_float(scan_end - scan_start),
        "returned_home": bool(math.isfinite(return_home_stamp)),
        "processing_source": str(source),
    }
    summary_path = output.with_name(output.stem + "_summary.json")
    with summary_path.open("w") as stream:
        json.dump(summary, stream, indent=2, sort_keys=True)
        stream.write("\n")

    visualization_path = output.with_name(
        output.stem + "_visualization.png"
    )
    if axes is not None:
        measured = np.asarray(measured_coords, dtype=float)
        axes.scatter(
            measured[:, 0], measured[:, 1], c=confidence,
            s=12, label="Original red/green classification",
        )
        if largest_cluster.size:
            axes.scatter(
                largest_cluster[:, 0], largest_cluster[:, 1],
                facecolors="none", edgecolors="tab:orange", s=35,
                label="Original largest cluster",
            )
        if centroid.size:
            axes.scatter(
                centroid[0], centroid[1], c="black", marker="x", s=90,
                linewidths=2, label="Original centroid",
            )
        axes.legend(loc="best")
        figure.canvas.draw()
        figure.canvas.flush_events()
        figure.savefig(str(visualization_path), dpi=160, bbox_inches="tight")

    emit(
        "completed",
        stamp=scan_end,
        output=str(output),
        summary=str(summary_path),
        visualization=str(visualization_path) if axes is not None else "",
        legacy_air_gap_detected=summary["legacy_air_gap_detected"],
        legacy_air_fraction=summary["legacy_air_fraction"],
        legacy_air_gap_centroid_mm=summary["legacy_air_gap_centroid_mm"],
        sample_count=sample_count,
    )
    if pyplot is not None and args.visualization_hold > 0.0:
        pyplot.pause(args.visualization_hold)


def main():
    try:
        run_scan()
    except Exception as exc:
        emit(
            "failed",
            error="{}: {}".format(type(exc).__name__, exc),
            stamp=time.time(),
        )
        raise


if __name__ == "__main__":
    main()
