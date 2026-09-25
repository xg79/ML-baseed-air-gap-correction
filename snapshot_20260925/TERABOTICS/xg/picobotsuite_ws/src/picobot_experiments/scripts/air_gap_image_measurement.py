#!/usr/bin/env python3
"""HTTP stage/THz acquisition based on air_gap_client_original.py."""

import argparse
import contextlib
import importlib.util
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
import requests


def emit(name, **values):
    values["event"] = name
    print(json.dumps(values), flush=True)


def generate_grid_coords(xmin, xmax, ymin, dy, ymax):
    """The original min/max alternating-X path, using dy between Y nodes."""
    if dy <= 0 or xmax <= xmin or ymax < ymin:
        raise ValueError("Invalid scan bounds or dy")
    y = np.arange(ymin, ymax + dy, dy, dtype=float)
    y[-1] = ymax
    x = np.empty(y.shape, dtype=float)
    x[::2] = xmin
    x[1::2] = xmax
    return np.column_stack((x, y))


class AirGapClient:
    def __init__(self, server_url, request_retries=5, retry_delay_s=0.5):
        self.server_url = server_url.rstrip("/")
        self.request_retries = max(0, int(request_retries))
        self.retry_delay_s = max(0.0, float(retry_delay_s))
        self.session = requests.Session()
        # The stage uses a private LAN address and must not follow desktop
        # HTTP proxy environment variables.
        self.session.trust_env = False

    def _json(self, response, operation):
        self._require_success(response, operation)
        try:
            return response.json()
        except ValueError as exc:
            raise RuntimeError("{} returned invalid JSON".format(operation)) from exc

    @staticmethod
    def _require_success(response, operation):
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            body = response.text.strip().replace("\n", " ")
            if len(body) > 300:
                body = body[:300] + "..."
            detail = ": {}".format(body) if body else ""
            raise RuntimeError(
                "Stage/THz {} failed with HTTP {}{}".format(
                    operation, response.status_code, detail
                )
            ) from exc

    @staticmethod
    def _retryable_response(response):
        body = " ".join(response.text.strip().lower().split())
        return bool(
            response.status_code in {409, 423, 429, 500, 502, 503, 504}
            or "busy" in body
            or "already moving" in body
        )

    def _get_with_retry(self, path, operation, timeout):
        last_error = None
        for attempt in range(self.request_retries + 1):
            try:
                response = self.session.get(
                    self.server_url + path, timeout=timeout
                )
            except requests.RequestException as exc:
                last_error = exc
                retryable = True
            else:
                if response.ok:
                    return response
                try:
                    self._require_success(response, operation)
                except RuntimeError as exc:
                    last_error = exc
                retryable = self._retryable_response(response)
            if not retryable or attempt >= self.request_retries:
                raise RuntimeError(
                    "{} failed: {}".format(operation, last_error)
                ) from last_error
            emit(
                "request_retry",
                operation=operation,
                attempt=attempt + 1,
                maximum_attempts=self.request_retries,
                delay_s=self.retry_delay_s,
                error=str(last_error),
                stamp=time.time(),
            )
            time.sleep(self.retry_delay_s)
        raise RuntimeError("{} failed: {}".format(operation, last_error))

    def initialize(self, ip, port):
        response = self.session.post(
            self.server_url + "/init",
            json={"ip": ip, "port": int(port)},
            timeout=15,
        )
        try:
            self._require_success(response, "initialization")
        except RuntimeError as init_error:
            # Some versions of the supplied server return HTTP 500 when its
            # singleton devices are already open. Accept that case only when
            # all read-only stage/THz endpoints prove that the devices work.
            try:
                self.position()
                pulse = self.pulse()
                axis = self.time_axis()
                if pulse.size != axis.size:
                    raise RuntimeError(
                        "pulse/time-axis lengths differ ({} != {})".format(
                            pulse.size, axis.size
                        )
                    )
            except Exception as readiness_error:
                raise RuntimeError(
                    "{}; readiness check failed: {}".format(
                        init_error, readiness_error
                    )
                ) from readiness_error
            return str(init_error)
        return ""

    def pulse(self):
        data = self._json(
            self._get_with_retry("/pulse", "pulse", 10), "pulse"
        )
        pulse = np.asarray(data.get("pulse", []), dtype=float)
        if pulse.size == 0:
            raise RuntimeError("THz server returned an empty pulse")
        return pulse

    def timestamped_pulse(self):
        """Timestamp a pulse at the midpoint of its HTTP round trip."""
        request_start = time.time()
        pulse = self.pulse()
        request_end = time.time()
        return pulse, (request_start + request_end) / 2.0, request_start, request_end

    def time_axis(self):
        data = self._json(
            self._get_with_retry("/time_axis", "time_axis", 10),
            "time_axis",
        )
        axis = np.asarray(data.get("time_axis", []), dtype=float)
        if axis.size == 0:
            raise RuntimeError("THz server returned an empty time axis")
        return axis

    def move(self, x, y, request_timeout):
        operation = "move to ({:.4f}, {:.4f}) mm".format(x, y)
        last_error = None
        for attempt in range(self.request_retries + 1):
            try:
                response = self.session.post(
                    self.server_url + "/move",
                    json={"x": float(x), "y": float(y)},
                    timeout=request_timeout,
                )
            except requests.Timeout:
                # The original client deliberately uses a short HTTP timeout
                # so acquisition continues while the remote stage is moving.
                return
            except requests.RequestException as exc:
                last_error = exc
                retryable = True
            else:
                if response.ok:
                    return
                try:
                    self._require_success(response, operation)
                except RuntimeError as exc:
                    last_error = exc
                retryable = self._retryable_response(response)
            if not retryable or attempt >= self.request_retries:
                raise RuntimeError(
                    "{} failed: {}".format(operation, last_error)
                ) from last_error
            emit(
                "request_retry",
                operation=operation,
                attempt=attempt + 1,
                maximum_attempts=self.request_retries,
                delay_s=self.retry_delay_s,
                error=str(last_error),
                stamp=time.time(),
            )
            time.sleep(self.retry_delay_s)

    def position(self):
        data = self._json(
            self._get_with_retry("/position", "position", 5),
            "position",
        )
        return float(data["x"]), float(data["y"])


def save_partial(path, **arrays):
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **arrays)


def wait_for_target(client, target, tolerance, timeout):
    """Wait for a stage target without taking a THz measurement."""
    deadline = time.monotonic() + timeout
    target = np.asarray(target, dtype=float)
    while True:
        measured = np.asarray(client.position(), dtype=float)
        if np.linalg.norm(measured - target) <= tolerance:
            return measured
        if time.monotonic() >= deadline:
            raise RuntimeError(
                "Stage timed out moving to ({:.4f}, {:.4f}) mm; last position "
                "was ({:.4f}, {:.4f}) mm".format(
                    target[0], target[1], measured[0], measured[1]
                )
            )
        time.sleep(0.05)


def move_stage_home(client, tolerance, timeout, event_prefix):
    """Command (0, 0), wait for it, and expose the homing state to ROS."""
    emit(event_prefix + "_start", x_mm=0.0, y_mm=0.0, stamp=time.time())
    client.move(0.0, 0.0, min(10.0, max(0.1, timeout)))
    measured = wait_for_target(
        client,
        np.array([0.0, 0.0]),
        tolerance,
        timeout,
    )
    completion_stamp = time.time()
    emit(
        event_prefix + "_complete",
        x_mm=float(measured[0]),
        y_mm=float(measured[1]),
        stamp=completion_stamp,
    )
    return completion_stamp


def run_measurement():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--terasmart-ip", default="127.0.0.1")
    parser.add_argument("--terasmart-port", type=int, default=8001)
    parser.add_argument("--point-seconds", type=float, required=True)
    parser.add_argument("--xmin", type=float, required=True)
    parser.add_argument("--xmax", type=float, required=True)
    parser.add_argument("--ymin", type=float, required=True)
    parser.add_argument("--ymax", type=float, required=True)
    parser.add_argument("--dy", type=float, required=True)
    parser.add_argument("--position-tolerance", type=float, default=0.001)
    parser.add_argument("--move-timeout", type=float, default=30.0)
    parser.add_argument("--home-timeout", type=float, default=60.0)
    parser.add_argument("--turn-settle", type=float, default=0.25)
    parser.add_argument("--request-retries", type=int, default=5)
    parser.add_argument("--request-retry-delay", type=float, default=0.5)
    parser.add_argument("--visualize", action="store_true")
    parser.add_argument("--visualization-hold", type=float, default=5.0)
    parser.add_argument("--probe-radius", type=float, default=12.5)
    parser.add_argument("--air-gap-processing-source", default="")
    parser.add_argument(
        "--reference-npz",
        default="",
        help="Reuse ref_start/time from a preceding in-air Air Gap detection",
    )
    args = parser.parse_args()

    client = AirGapClient(
        args.server_url,
        request_retries=args.request_retries,
        retry_delay_s=args.request_retry_delay,
    )
    output = Path(args.output).expanduser()
    if args.initialize:
        initialization_warning = client.initialize(
            args.terasmart_ip, args.terasmart_port
        )
        if initialization_warning:
            emit(
                "initialization_already_ready",
                warning=initialization_warning,
                stamp=time.time(),
            )
        time.sleep(2.0)

    coords_requested = generate_grid_coords(
        args.xmin, args.xmax, args.ymin, args.dy, args.ymax
    )

    figure = None
    axes = None
    pyplot = None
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
            axes.scatter(
                -coords_requested[:, 1],
                -coords_requested[:, 0],
                marker="o", s=22, color="tab:blue", label="Requested path",
            )
            axes.set_aspect("equal", adjustable="box")
            axes.set_xlabel("X (mm)")
            axes.set_ylabel("Y (mm)")
            axes.set_title("THz stage scan")
            axes.legend(loc="best")
            figure.canvas.draw()
            figure.canvas.flush_events()
        except Exception as exc:
            emit("visualization_error", error=str(exc), stamp=time.time())
            figure = axes = pyplot = None
    initial_home_stamp = move_stage_home(
        client,
        args.position_tolerance,
        args.home_timeout,
        "initial_home",
    )

    if args.reference_npz:
        reference_source = Path(args.reference_npz).expanduser()
        with np.load(str(reference_source), allow_pickle=False) as saved_reference:
            reference = np.asarray(saved_reference["ref_start"], dtype=float)
            time_axis = np.asarray(saved_reference["time"], dtype=float)
            reference_request_start = float(
                saved_reference["reference_request_start_wall"]
                if "reference_request_start_wall" in saved_reference
                else float("nan")
            )
            reference_request_end = float(
                saved_reference["reference_completed_wall"]
                if "reference_completed_wall" in saved_reference
                else float("nan")
            )
            reference_stamp = reference_request_end
        emit(
            "reference_reused",
            source=str(reference_source.resolve()),
            stamp=time.time(),
        )
    else:
        reference, reference_stamp, reference_request_start, reference_request_end = (
            client.timestamped_pulse()
        )
        time_axis = client.time_axis()
    save_partial(
        output,
        time=time_axis,
        ref_start=reference,
        requested_stage_path_mm=coords_requested,
        reference_stamp=reference_stamp,
        reference_request_start=reference_request_start,
        reference_request_end=reference_request_end,
        initial_home_stamp=initial_home_stamp,
        acquisition_complete=False,
    )
    emit("reference_ready", stamp=reference_stamp)
    if sys.stdin.readline().strip() != "CONTINUE":
        raise RuntimeError("Experiment did not authorize point/image measurement")

    point_start = time.time()
    emit("point_start", stamp=point_start)
    point_waveforms = []
    point_stamps = []
    point_request_start = []
    point_request_end = []
    while time.time() - point_start < args.point_seconds:
        pulse, stamp, request_start, request_end = client.timestamped_pulse()
        point_waveforms.append(pulse)
        point_stamps.append(stamp)
        point_request_start.append(request_start)
        point_request_end.append(request_end)
    point_end = time.time()
    point_waveforms = np.asarray(point_waveforms)
    save_partial(
        output,
        time=time_axis,
        ref_start=reference,
        point_wfs=point_waveforms,
        point_stamps=np.asarray(point_stamps),
        point_request_start=np.asarray(point_request_start),
        point_request_end=np.asarray(point_request_end),
        point_start=point_start,
        point_end=point_end,
        requested_stage_path_mm=coords_requested,
        initial_home_stamp=initial_home_stamp,
        acquisition_complete=False,
    )
    emit("point_end", stamp=point_end)

    measured_coords = []
    image_waveforms = []
    image_stamps = []
    image_request_start = []
    image_request_end = []
    image_init_start = time.time()
    image_start = float("nan")
    return_home_stamp = float("nan")
    last_completed_node = -1

    def save_image_state(complete, image_end_value, failure_error=""):
        save_partial(
            output,
            # Original air-gap-compatible keys:
            time=time_axis,
            coords=np.asarray(measured_coords),
            wfs=np.asarray(image_waveforms),
            ref_start=reference,
            # Additional aligned experiment data:
            point_wfs=point_waveforms,
            point_stamps=np.asarray(point_stamps),
            point_request_start=np.asarray(point_request_start),
            point_request_end=np.asarray(point_request_end),
            image_pulse_stamps=np.asarray(image_stamps),
            image_request_start=np.asarray(image_request_start),
            image_request_end=np.asarray(image_request_end),
            requested_stage_path_mm=coords_requested,
            reference_stamp=reference_stamp,
            reference_request_start=reference_request_start,
            reference_request_end=reference_request_end,
            point_start=point_start,
            point_end=point_end,
            image_init_start=image_init_start,
            image_start=image_start,
            image_end=image_end_value,
            initial_home_stamp=initial_home_stamp,
            return_home_stamp=return_home_stamp,
            completed_path_node=last_completed_node,
            failure_error=failure_error,
            acquisition_complete=complete,
        )

    try:
        # Match PicoComs image_init_pos: reach node zero before image sampling.
        # The move itself contains no THz acquisition.
        first_target = coords_requested[0]
        emit(
            "image_initializing",
            index=0,
            target_x_mm=float(first_target[0]),
            target_y_mm=float(first_target[1]),
            stamp=image_init_start,
        )
        client.move(first_target[0], first_target[1], 10.0)
        wait_for_target(
            client,
            first_target,
            args.position_tolerance,
            args.move_timeout,
        )
        last_completed_node = 0
        time.sleep(args.turn_settle)
        if axes is not None:
            axes.scatter(
                -float(first_target[1]), -float(first_target[0]),
                marker="o", color="tab:green", s=35,
            )
            figure.canvas.draw()
            figure.canvas.flush_events()

        image_start = time.time()
        emit("image_start", stamp=image_start)

        # PicoComs starts image_movement at node 1. Before every new leg it
        # stops the previous move, waits 0.25 s, sends both axes, then waits
        # another 0.25 s. This HTTP server exposes no stop endpoint, so target
        # confirmation plus the same settling windows is the safe equivalent.
        for target_index in range(1, len(coords_requested)):
            target = coords_requested[target_index]
            if axes is not None:
                plot_x = -float(target[1])
                plot_y = -float(target[0])
                previous = coords_requested[target_index - 1]
                axes.scatter(plot_x, plot_y, marker="o", color="r", s=30)
                axes.plot(
                    [-float(previous[1]), plot_x],
                    [-float(previous[0]), plot_y],
                    linestyle="--", linewidth=0.5, color="r",
                )
                figure.canvas.draw()
                figure.canvas.flush_events()

            # _stop_movement in PicoComs includes one settle interval, and
            # image_movement adds another before issuing the next MoveTo.
            time.sleep(2.0 * args.turn_settle)
            client.move(target[0], target[1], 0.1)
            time.sleep(args.turn_settle)

            deadline = time.monotonic() + args.move_timeout
            while True:
                x0, y0 = client.position()
                pulse, pulse_stamp, request_start, request_end = (
                    client.timestamped_pulse()
                )
                x1, y1 = client.position()
                measured = np.array([(x0 + x1) / 2.0, (y0 + y1) / 2.0])

                # Preserve the coordinate convention used by the supplied client.
                measured_coords.append([-measured[1], -measured[0]])
                image_waveforms.append(pulse)
                image_stamps.append(pulse_stamp)
                image_request_start.append(request_start)
                image_request_end.append(request_end)

                if np.linalg.norm(measured - target) <= args.position_tolerance:
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        "Stage timed out moving to node {} ({}, {})".format(
                            target_index, target[0], target[1]
                        )
                    )

            last_completed_node = target_index
            save_image_state(False, time.time())
            emit(
                "image_node",
                index=target_index,
                sample_count=len(image_waveforms),
                x_mm=float(measured_coords[-1][0]),
                y_mm=float(measured_coords[-1][1]),
                stamp=time.time(),
            )
        image_end = time.time()
        # Returning to (0, 0) is part of a successful trial. Do not report the
        # acquisition complete until the position endpoint confirms home.
        return_home_stamp = move_stage_home(
            client,
            args.position_tolerance,
            args.home_timeout,
            "return_home",
        )
    except Exception as exc:
        # Keep the reference, point measurement, and every completed/in-flight
        # image sample so a failed attempt remains inspectable.
        save_image_state(
            False,
            time.time(),
            "{}: {}".format(type(exc).__name__, exc),
        )
        raise

    measured_coords = np.asarray(measured_coords)
    image_waveforms = np.asarray(image_waveforms)
    save_image_state(True, image_end)

    visualization_path = str(output.with_name(output.stem + "_visualization.png"))
    if axes is not None:
        try:
            processing_path = Path(args.air_gap_processing_source).expanduser()
            spec = importlib.util.spec_from_file_location(
                "air_gap_client_original_processing", processing_path
            )
            processing_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(processing_module)
            # The original processor prints complete waveform arrays. Keep the
            # parent process' stdout reserved for JSON synchronization events.
            with contextlib.redirect_stdout(io.StringIO()):
                processed = processing_module.THz_processing(str(output))

            axes.scatter(
                measured_coords[:, 0], measured_coords[:, 1],
                c=processed.confidence_array, s=12, label="Air-gap classification",
            )
            if processed.largest_cluster is not None:
                cluster = np.asarray(processed.largest_cluster)
                axes.scatter(
                    cluster[:, 0], cluster[:, 1],
                    facecolors="none", edgecolors="tab:orange", s=35,
                    label="Largest cluster",
                )
            if processed.air_gap_centroid is not None:
                centroid = np.asarray(processed.air_gap_centroid)
                axes.scatter(
                    centroid[0], centroid[1], c="black", marker="x", s=90,
                    linewidths=2, label="Air-gap centroid",
                )
            axes.legend(loc="best")
            figure.canvas.draw()
            figure.canvas.flush_events()
        except Exception as exc:
            emit("visualization_processing_error", error=str(exc), stamp=time.time())
        finally:
            figure.savefig(visualization_path, dpi=160, bbox_inches="tight")

    emit(
        "completed", stamp=image_end, output=str(output),
        visualization=visualization_path if axes is not None else "",
    )
    if pyplot is not None and args.visualization_hold > 0:
        pyplot.pause(args.visualization_hold)


def main():
    try:
        run_measurement()
    except Exception as exc:
        emit(
            "failed",
            error="{}: {}".format(type(exc).__name__, exc),
            stamp=time.time(),
        )
        raise


if __name__ == "__main__":
    main()
