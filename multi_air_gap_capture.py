#!/usr/bin/env python3
"""Repeated zigzag THz data collection without ROS or robot processes.

The remote Windows Flask server that owns the THz device and XY stage must
already be running. One air reference is captured at the start of the session
and reused for every skin scan saved in that session.
"""

import argparse
import io
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import requests

from scripts.scan_patterns import generate_zigzag_pattern


DEFAULT_SERVER_URL = "http://192.170.10.10:5000"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "test" / "multi_capture"


class RemoteDeviceError(RuntimeError):
    pass


class RemoteTHzStageClient:
    def __init__(self, server_url, request_timeout=10.0, scan_timeout=600.0):
        self.server_url = server_url.rstrip("/")
        self.request_timeout = request_timeout
        self.scan_timeout = scan_timeout
        self.session = requests.Session()

    def _request(self, method, endpoint, **kwargs):
        url = self.server_url + endpoint
        attempts = kwargs.pop("attempts", 1)
        last_error = None
        for attempt in range(attempts):
            try:
                response = self.session.request(method, url, **kwargs)
                response.raise_for_status()
                return response
            except requests.RequestException as exc:
                detail = None
                if getattr(exc, "response", None) is not None:
                    try:
                        detail = exc.response.json().get("error")
                    except (ValueError, AttributeError):
                        detail = exc.response.text.strip()
                last_error = "{}{}".format(
                    exc, "" if not detail else "; server error: {}".format(detail)
                )
                if attempt + 1 < attempts:
                    time.sleep(0.1)
        raise RemoteDeviceError(
            "{} {} failed after {} attempt(s): {}".format(
                method, url, attempts, last_error
            )
        )

    def initialize(
        self,
        device_ip="127.0.0.1",
        device_port=8001,
        serial_number="101536604",
        velocity=2.5,
        acceleration=45.0,
        force_reconnect=False,
    ):
        response = self._request(
            "POST",
            "/init",
            json={
                "ip": device_ip,
                "port": device_port,
                "serial_number": serial_number,
                "velocity": velocity,
                "acceleration": acceleration,
                "force_reconnect": bool(force_reconnect),
            },
            timeout=max(self.request_timeout, 30.0),
        )
        return response.json()

    def devices(self):
        response = self._request(
            "GET", "/devices", timeout=self.request_timeout
        )
        return response.json()

    def capture_reference(self, averages):
        response = self._request(
            "POST",
            "/reference",
            json={"averages": int(averages)},
            timeout=max(self.request_timeout, 30.0),
        )
        body = response.json()
        reference = np.asarray(body.get("reference", []), dtype=float)
        reference_samples = np.asarray(body.get("reference_samples", []), dtype=float)
        time_axis = np.asarray(body.get("time_axis", []), dtype=float)
        if (
            reference.ndim != 1
            or reference.size == 0
            or reference_samples.ndim != 2
            or time_axis.ndim != 1
            or time_axis.size != reference.size
        ):
            raise RemoteDeviceError("The /reference response is incomplete or invalid")
        return reference, reference_samples, time_axis

    def home(self, position_tolerance, position_timeout):
        response = self._request(
            "POST",
            "/home",
            json={
                "position_tolerance": float(position_tolerance),
                "position_timeout": float(position_timeout),
            },
            timeout=max(self.request_timeout, position_timeout + 5.0),
        )
        return response.json()

    def scan_lines(
        self,
        lines,
        position_tolerance,
        segment_timeout,
        before_move_delay,
        sample_start_delay,
    ):
        response = self._request(
            "POST",
            "/scan",
            json={
                "lines": np.asarray(lines, dtype=float).tolist(),
                "position_tolerance": float(position_tolerance),
                "segment_timeout": float(segment_timeout),
                "before_move_delay": float(before_move_delay),
                "sample_start_delay": float(sample_start_delay),
                "return_home": True,
            },
            timeout=self.scan_timeout,
        )
        try:
            with np.load(io.BytesIO(response.content), allow_pickle=False) as data:
                result = {key: np.asarray(data[key]) for key in data.files}
        except Exception as exc:
            raise RemoteDeviceError(
                "The /scan endpoint did not return a valid NPZ result"
            ) from exc

        required = ("raw_stage_coords", "raw_wfs", "raw_line_ids", "time")
        missing = [key for key in required if key not in result]
        if missing:
            raise RemoteDeviceError(
                "The /scan result is missing arrays: {}".format(missing)
            )
        return result


def stage_to_saved_coords(stage_coords):
    """Match the coordinate convention used by air_gap_client.py."""
    stage_coords = np.asarray(stage_coords, dtype=float)
    return np.stack((-stage_coords[..., 1], -stage_coords[..., 0]), axis=-1)


def zigzag_line_targets(radius, num_lines, samples_per_line):
    """Return equal-length horizontal lines in true serpentine scan order."""
    if radius <= 0:
        raise ValueError("radius must be positive")
    if num_lines < 2:
        raise ValueError("num_lines must be at least 2")
    if samples_per_line < 2:
        raise ValueError("samples_per_line must be at least 2")

    y_positions = np.linspace(-radius, radius, num_lines)
    lines = np.empty((num_lines, samples_per_line, 2), dtype=float)
    for line_index, y in enumerate(y_positions):
        if line_index % 2 == 0:
            x_positions = np.linspace(-radius, radius, samples_per_line)
        else:
            x_positions = np.linspace(radius, -radius, samples_per_line)
        lines[line_index, :, 0] = x_positions
        lines[line_index, :, 1] = y
    return lines


def try_return_home(client, position_tolerance, position_timeout):
    print("Returning stage home...")
    try:
        client.home(position_tolerance, position_timeout)
        return True
    except RemoteDeviceError as exc:
        print("Warning: could not return the stage home: {}".format(exc))
        return False


def resample_line_samples(raw_positions, raw_waveforms, target_positions):
    """Interpolate irregular continuous measurements onto fixed spatial points."""
    raw_positions = np.asarray(raw_positions, dtype=float)
    raw_waveforms = np.asarray(raw_waveforms, dtype=float)
    target_positions = np.asarray(target_positions, dtype=float)
    if raw_positions.shape[0] < 2:
        raise RemoteDeviceError("A scan line needs at least two raw measurements")

    line_vector = target_positions[-1] - target_positions[0]
    line_length = np.linalg.norm(line_vector)
    unit_vector = line_vector / line_length
    raw_progress = np.dot(raw_positions - target_positions[0], unit_vector)
    target_progress = np.dot(target_positions - target_positions[0], unit_vector)

    order = np.argsort(raw_progress)
    raw_progress = raw_progress[order]
    raw_positions = raw_positions[order]
    raw_waveforms = raw_waveforms[order]

    # Repeated position readings are common near line endpoints. Average their
    # pulses so interpolation always uses strictly increasing positions.
    rounded_progress = np.round(raw_progress, decimals=6)
    unique_progress, inverse = np.unique(rounded_progress, return_inverse=True)
    position_sums = np.zeros((unique_progress.size, 2), dtype=float)
    waveform_sums = np.zeros(
        (unique_progress.size, raw_waveforms.shape[1]), dtype=float
    )
    counts = np.zeros(unique_progress.size, dtype=float)
    np.add.at(position_sums, inverse, raw_positions)
    np.add.at(waveform_sums, inverse, raw_waveforms)
    np.add.at(counts, inverse, 1.0)
    unique_positions = position_sums / counts[:, None]
    unique_waveforms = waveform_sums / counts[:, None]

    if unique_progress.size < 2:
        raise RemoteDeviceError("A scan line did not contain spatial movement")
    coverage_tolerance = max(line_length * 0.01, 0.02)
    if (
        unique_progress[0] > target_progress[0] + coverage_tolerance
        or unique_progress[-1] < target_progress[-1] - coverage_tolerance
    ):
        raise RemoteDeviceError(
            "Raw samples do not cover the complete scan line: {:.3f} to {:.3f} mm".format(
                unique_progress[0], unique_progress[-1]
            )
        )

    target_progress = np.clip(
        target_progress, unique_progress[0], unique_progress[-1]
    )
    high = np.searchsorted(unique_progress, target_progress, side="right")
    high = np.clip(high, 1, unique_progress.size - 1)
    low = high - 1
    denominator = unique_progress[high] - unique_progress[low]
    alpha = (target_progress - unique_progress[low]) / denominator

    positions = (
        unique_positions[low] * (1.0 - alpha[:, None])
        + unique_positions[high] * alpha[:, None]
    )
    waveforms = (
        unique_waveforms[low] * (1.0 - alpha[:, None])
        + unique_waveforms[high] * alpha[:, None]
    )
    return positions, waveforms


def capture_zigzag_scan(
    client,
    radius,
    num_lines,
    samples_per_line,
    position_tolerance,
    position_timeout,
    before_move_delay,
    sample_start_delay,
):
    target_stage_coords = zigzag_line_targets(
        radius, num_lines, samples_per_line
    )
    endpoint_lines = target_stage_coords[:, [0, -1], :]
    server_result = client.scan_lines(
        endpoint_lines,
        position_tolerance=position_tolerance,
        segment_timeout=position_timeout,
        before_move_delay=before_move_delay,
        sample_start_delay=sample_start_delay,
    )

    raw_stage_coords = np.asarray(server_result["raw_stage_coords"], dtype=float)
    raw_waveforms = np.asarray(server_result["raw_wfs"], dtype=float)
    raw_line_ids = np.asarray(server_result["raw_line_ids"], dtype=int)
    if raw_stage_coords.ndim != 2 or raw_stage_coords.shape[1] != 2:
        raise RemoteDeviceError("Server raw_stage_coords must have shape N x 2")
    if raw_waveforms.ndim != 2 or raw_waveforms.shape[0] != raw_stage_coords.shape[0]:
        raise RemoteDeviceError("Server raw_wfs must have shape N x waveform_length")
    if raw_line_ids.shape != (raw_stage_coords.shape[0],):
        raise RemoteDeviceError("Server raw_line_ids must contain one ID per sample")

    line_stage_coords = np.empty((num_lines, samples_per_line, 2), dtype=float)
    line_waveforms = np.empty(
        (num_lines, samples_per_line, raw_waveforms.shape[1]), dtype=float
    )
    raw_samples_per_line = []
    line_max_raw_spacing_mm = []

    for line_index in range(num_lines):
        mask = raw_line_ids == line_index
        raw_line_positions = raw_stage_coords[mask]
        raw_line_waveforms = raw_waveforms[mask]
        measured_positions, measured_waveforms = resample_line_samples(
            raw_line_positions,
            raw_line_waveforms,
            target_stage_coords[line_index],
        )

        line_stage_coords[line_index] = measured_positions
        line_waveforms[line_index] = measured_waveforms
        raw_samples_per_line.append(raw_line_positions.shape[0])
        raw_x = np.sort(raw_line_positions[:, 0])
        max_spacing = np.max(np.diff(raw_x)) if raw_x.size > 1 else np.inf
        line_max_raw_spacing_mm.append(max_spacing)
        print(
            "    Raw measurements: {}, maximum x spacing: {:.3f} mm".format(
                raw_line_positions.shape[0], max_spacing
            )
        )

    line_coords = stage_to_saved_coords(line_stage_coords)
    grid_stage_coords = line_stage_coords.copy()
    grid_coords = line_coords.copy()
    grid_waveforms = line_waveforms.copy()
    for line_index in range(1, num_lines, 2):
        grid_stage_coords[line_index] = grid_stage_coords[line_index, ::-1]
        grid_coords[line_index] = grid_coords[line_index, ::-1]
        grid_waveforms[line_index] = grid_waveforms[line_index, ::-1]

    return {
        "line_target_stage_coords": target_stage_coords,
        "line_stage_coords": line_stage_coords,
        "line_coords": line_coords,
        "line_wfs": line_waveforms,
        "grid_stage_coords": grid_stage_coords,
        "grid_coords": grid_coords,
        "grid_wfs": grid_waveforms,
        "raw_stage_coords": raw_stage_coords,
        "raw_coords": stage_to_saved_coords(raw_stage_coords),
        "raw_wfs": raw_waveforms,
        "raw_line_ids": raw_line_ids,
        "raw_samples_per_line": np.asarray(raw_samples_per_line, dtype=int),
        "line_max_raw_spacing_mm": np.asarray(
            line_max_raw_spacing_mm, dtype=float
        ),
        "server_line_durations": np.asarray(
            server_result.get("line_durations", []), dtype=float
        ),
        "server_time_axis": np.asarray(server_result["time"], dtype=float),
        "zigzag_waypoints": generate_zigzag_pattern(radius, num_lines),
    }


def safe_label(label):
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", label.strip())
    return cleaned.strip("._-")[:40]


def atomic_save_npz(path, **arrays):
    path = Path(path)
    temporary_path = path.with_name(path.name + ".tmp")
    with temporary_path.open("wb") as output:
        np.savez(output, **arrays)
    os.replace(str(temporary_path), str(path))


def atomic_write_json(path, data):
    path = Path(path)
    temporary_path = path.with_name(path.name + ".tmp")
    with temporary_path.open("w", encoding="utf-8") as output:
        json.dump(data, output, indent=2, sort_keys=True)
        output.write("\n")
    os.replace(str(temporary_path), str(path))


def save_scan(
    path,
    scan,
    reference,
    time_axis,
    radius,
    num_lines,
    samples_per_line,
    scan_index,
    label,
    captured_at,
):
    line_wfs = scan["line_wfs"]
    line_coords = scan["line_coords"]
    line_stage_coords = scan["line_stage_coords"]
    line_target_stage_coords = scan["line_target_stage_coords"]
    line_directions = np.where(np.arange(num_lines) % 2 == 0, 1, -1)

    atomic_save_npz(
        path,
        time=time_axis,
        # Legacy flat arrays are kept in true acquisition order for LSTM/GRU.
        coords=line_coords.reshape(-1, 2),
        wfs=line_wfs.reshape(-1, line_wfs.shape[-1]),
        ref_start=reference,
        stage_coords=line_stage_coords.reshape(-1, 2),
        target_stage_coords=line_target_stage_coords.reshape(-1, 2),
        line_coords=line_coords,
        line_stage_coords=line_stage_coords,
        line_target_stage_coords=line_target_stage_coords,
        line_wfs=line_wfs,
        line_ids=np.repeat(np.arange(num_lines), samples_per_line),
        line_sample_indices=np.tile(np.arange(samples_per_line), num_lines),
        line_directions=line_directions,
        # Grid arrays reverse odd lines so every row has the same x direction.
        grid_coords=scan["grid_coords"],
        grid_stage_coords=scan["grid_stage_coords"],
        grid_wfs=scan["grid_wfs"],
        raw_coords=scan["raw_coords"],
        raw_stage_coords=scan["raw_stage_coords"],
        raw_wfs=scan["raw_wfs"],
        raw_line_ids=scan["raw_line_ids"],
        raw_samples_per_line=scan["raw_samples_per_line"],
        line_max_raw_spacing_mm=scan["line_max_raw_spacing_mm"],
        server_line_durations=scan["server_line_durations"],
        zigzag_waypoints=scan["zigzag_waypoints"],
        num_lines=np.asarray(num_lines),
        samples_per_line=np.asarray(samples_per_line),
        radius_mm=np.asarray(radius),
        scan_pattern=np.asarray("zigzag"),
        scan_index=np.asarray(scan_index),
        label=np.asarray(label),
        captured_at=np.asarray(captured_at),
    )


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Capture repeated continuous zigzag THz scans using one air reference. "
            "The remote THz/stage Flask server must already be running."
        )
    )
    parser.add_argument("--server-url", default=DEFAULT_SERVER_URL)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--radius", type=float, default=7.0)
    parser.add_argument("--num-lines", type=int, default=8)
    parser.add_argument("--samples-per-line", type=int, default=80)
    parser.add_argument("--position-tolerance", type=float, default=0.05)
    parser.add_argument("--position-timeout", type=float, default=30.0)
    parser.add_argument("--before-move-delay", type=float, default=0.25)
    parser.add_argument("--sample-start-delay", type=float, default=0.25)
    parser.add_argument("--request-timeout", type=float, default=10.0)
    parser.add_argument("--scan-request-timeout", type=float, default=600.0)
    parser.add_argument("--reference-averages", type=int, default=1)
    parser.add_argument("--device-ip", default="127.0.0.1")
    parser.add_argument("--device-port", type=int, default=8001)
    parser.add_argument("--stage-serial", default="101536604")
    parser.add_argument("--stage-velocity", type=float, default=2.5)
    parser.add_argument("--stage-acceleration", type=float, default=45.0)
    parser.add_argument(
        "--force-reconnect",
        action="store_true",
        help="Ask the Windows server to disconnect its stage object before init.",
    )
    parser.add_argument(
        "--skip-init",
        action="store_true",
        help="Do not call the remote /init endpoint.",
    )
    return parser


def validate_args(args):
    if args.radius <= 0:
        raise ValueError("--radius must be positive")
    if args.num_lines < 2:
        raise ValueError("--num-lines must be at least 2")
    if args.samples_per_line < 2:
        raise ValueError("--samples-per-line must be at least 2")
    if args.position_tolerance <= 0:
        raise ValueError("--position-tolerance must be positive")
    if args.position_timeout <= 0:
        raise ValueError("--position-timeout must be positive")
    if args.before_move_delay < 0 or args.sample_start_delay < 0:
        raise ValueError("scan delays cannot be negative")
    if args.scan_request_timeout <= 0:
        raise ValueError("--scan-request-timeout must be positive")
    if args.stage_velocity <= 0 or args.stage_acceleration <= 0:
        raise ValueError("stage velocity and acceleration must be positive")
    if args.reference_averages < 1:
        raise ValueError("--reference-averages must be at least 1")


def main(argv=None):
    args = build_parser().parse_args(argv)
    validate_args(args)

    session_started_at = datetime.now().astimezone()
    session_name = session_started_at.strftime("session_%Y%m%d_%H%M%S")
    session_dir = args.output_dir.expanduser().resolve() / session_name
    session_dir.mkdir(parents=True, exist_ok=False)

    client = RemoteTHzStageClient(
        args.server_url,
        request_timeout=args.request_timeout,
        scan_timeout=args.scan_request_timeout,
    )
    manifest = {
        "session_started_at": session_started_at.isoformat(),
        "server_url": args.server_url,
        "scan_pattern": "zigzag",
        "radius_mm": args.radius,
        "num_lines": args.num_lines,
        "samples_per_line": args.samples_per_line,
        "position_tolerance_mm": args.position_tolerance,
        "position_timeout_seconds": args.position_timeout,
        "before_move_delay_seconds": args.before_move_delay,
        "sample_start_delay_seconds": args.sample_start_delay,
        "scan_request_timeout_seconds": args.scan_request_timeout,
        "stage_serial": args.stage_serial,
        "stage_velocity_mm_s": args.stage_velocity,
        "stage_acceleration_mm_s2": args.stage_acceleration,
        "reference_averages": args.reference_averages,
        "coordinate_convention": "coords = [-stage_y, -stage_x]",
        "sequence_order": "true serpentine acquisition order",
        "grid_order": "each line normalized to increasing stage x",
        "scans": [],
    }
    manifest_path = session_dir / "session.json"

    print("Output session: {}".format(session_dir))
    print("This script does not start ROS, the robot, or a local Flask server.")
    print("It only calls the remote THz/stage Flask server at {}.".format(args.server_url))

    stage_control_started = False
    try:
        if not args.skip_init:
            print("Initializing remote THz and stage devices...")
            try:
                device_info = client.devices()
                print(
                    "Windows detected Kinesis devices: {}".format(
                        device_info.get("detected_devices", [])
                    )
                )
            except RemoteDeviceError as exc:
                print("Warning: device discovery endpoint failed: {}".format(exc))
            init_result = client.initialize(
                args.device_ip,
                args.device_port,
                serial_number=args.stage_serial,
                velocity=args.stage_velocity,
                acceleration=args.stage_acceleration,
                force_reconnect=args.force_reconnect,
            )
            manifest["connected_stage_serial"] = init_result.get("serial_number")
            print(
                "Connected stage serial: {}".format(
                    init_result.get("serial_number", "unknown")
                )
            )

        print("Moving stage home...")
        stage_control_started = True
        client.home(args.position_tolerance, args.position_timeout)

        input(
            "\nRemove the object so the THz path contains AIR only, "
            "then press ENTER to capture the session reference: "
        )
        reference, reference_samples, time_axis = client.capture_reference(
            args.reference_averages
        )
        reference_captured_at = datetime.now().astimezone().isoformat()
        atomic_save_npz(
            session_dir / "reference.npz",
            time=time_axis,
            ref_start=reference,
            reference_samples=reference_samples,
            captured_at=np.asarray(reference_captured_at),
        )
        manifest["reference_captured_at"] = reference_captured_at
        atomic_write_json(manifest_path, manifest)
        print("Air reference saved. It will be reused for every scan in this session.")

        scan_index = 1
        while True:
            command = input(
                "\nPlace or reposition the object. Press ENTER to scan, "
                "type a label and press ENTER to scan with that label, "
                "or type q to finish: "
            ).strip()
            if command.lower() in {"q", "quit", "exit"}:
                break

            label = command
            captured_at = datetime.now().astimezone()
            print(
                "Starting scan {:04d}: {} zigzag lines x {} samples".format(
                    scan_index, args.num_lines, args.samples_per_line
                )
            )
            started = time.monotonic()
            try:
                scan = capture_zigzag_scan(
                    client,
                    radius=args.radius,
                    num_lines=args.num_lines,
                    samples_per_line=args.samples_per_line,
                    position_tolerance=args.position_tolerance,
                    position_timeout=args.position_timeout,
                    before_move_delay=args.before_move_delay,
                    sample_start_delay=args.sample_start_delay,
                )
            except RemoteDeviceError:
                try_return_home(
                    client, args.position_tolerance, args.position_timeout
                )
                raise

            if scan["line_wfs"].shape[-1] != reference.size:
                raise RemoteDeviceError(
                    "Scan pulse length {} does not match reference length {}".format(
                        scan["line_wfs"].shape[-1], reference.size
                    )
                )
            if (
                scan["server_time_axis"].shape != time_axis.shape
                or not np.allclose(scan["server_time_axis"], time_axis)
            ):
                raise RemoteDeviceError(
                    "THz time axis changed between reference and scan"
                )

            label_suffix = safe_label(label)
            file_name = "scan_{:04d}".format(scan_index)
            if label_suffix:
                file_name += "_" + label_suffix
            scan_path = session_dir / (file_name + ".npz")
            save_scan(
                scan_path,
                scan,
                reference,
                time_axis,
                args.radius,
                args.num_lines,
                args.samples_per_line,
                scan_index,
                label,
                captured_at.isoformat(),
            )

            duration = time.monotonic() - started
            manifest["scans"].append(
                {
                    "scan_index": scan_index,
                    "file": scan_path.name,
                    "label": label,
                    "captured_at": captured_at.isoformat(),
                    "duration_seconds": duration,
                    "num_lines": args.num_lines,
                    "samples_per_line": args.samples_per_line,
                    "total_samples": args.num_lines * args.samples_per_line,
                    "raw_samples": int(scan["raw_wfs"].shape[0]),
                }
            )
            atomic_write_json(manifest_path, manifest)
            print(
                "Saved {} with exactly {} samples on each of {} lines ({:.1f}s).".format(
                    scan_path, args.samples_per_line, args.num_lines, duration
                )
            )
            scan_index += 1

    except (KeyboardInterrupt, EOFError):
        print("\nCollection stopped by user.")
    except (RemoteDeviceError, ValueError) as exc:
        print("\nCollection failed: {}".format(exc))
        return 1
    finally:
        if stage_control_started:
            try_return_home(client, args.position_tolerance, args.position_timeout)

    print("Session complete: {}".format(session_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
