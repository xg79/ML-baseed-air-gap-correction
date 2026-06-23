#!/usr/bin/env python3
"""Windows-only Flask server for THz/stage zigzag acquisition.

Run this file on the Windows computer connected to the Thorlabs M30XY stage
and TeraSmart ScanControl. One /scan request owns both devices for the entire
scan, avoiding concurrent /move, /position, and /pulse requests.
"""

import io
import socket
import threading
import time

import clr
import numpy as np
from flask import Flask, Response, jsonify, request
from thz_socket_protocol import (
    receive_control_response,
    receive_exactly,
    unpack_values,
)


clr.AddReference(
    r"C:\Program Files\Thorlabs\Kinesis\Thorlabs.MotionControl.DeviceManagerCLI.dll"
)
clr.AddReference(
    r"C:\Program Files\Thorlabs\Kinesis\Thorlabs.MotionControl.GenericMotorCLI.dll"
)
clr.AddReference(
    r"C:\Program Files\Thorlabs\Kinesis\Thorlabs.MotionControl.Benchtop.DCServoCLI.dll"
)

from System import Decimal
from Thorlabs.MotionControl.Benchtop.DCServoCLI import BenchtopDCServo
from Thorlabs.MotionControl.DeviceManagerCLI import DeviceManagerCLI


DEFAULT_SERIAL_NUMBER = "101536604"
DEFAULT_THz_IP = "127.0.0.1"
DEFAULT_THz_PORT = 8001


class THz:
    def __init__(self, ip, port, socket_timeout=5.0):
        self.ip_addr = ip
        self.port = int(port)
        self.socket_timeout = float(socket_timeout)
        self.start_time = -350
        self.end_time = -300
        self.numpoints = None
        self.time_axis = None
        self.connect()

    def submit(self, command, type_id, recv_size, exact_length=False):
        with socket.create_connection(
            (self.ip_addr, self.port), timeout=self.socket_timeout
        ) as sock:
            sock.settimeout(self.socket_timeout)
            sock.sendall(command.encode("utf-8"))
            time.sleep(0.075)
            if exact_length:
                payload = receive_exactly(sock, recv_size)
            else:
                payload = receive_control_response(sock, type_id, recv_size)
        return unpack_values(type_id, payload)

    def connect(self):
        self.submit("STOP", "?", 8)
        self.submit("GETSTATUS", "i", 32)
        self.submit("SETSTARTVALUE {}".format(self.start_time), "?", 8)
        self.submit("SETENDVALUE {}".format(self.end_time), "?", 8)
        self.submit("START", "?", 8)
        time.sleep(3.0)
        self.numpoints = int(self.submit("GETNUMBEROFPOINTS", "i", 32)[0])
        if self.numpoints <= 0:
            raise RuntimeError(
                "THz returned invalid number of points: {}".format(self.numpoints)
            )
        self.time_axis = np.asarray(
            self.submit(
                "GETTIMEAXIS",
                "d",
                8 * self.numpoints,
                exact_length=True,
            ),
            dtype=float,
        )
        print("Connected to TeraSMART ScanControl: {} points".format(self.numpoints))

    def record_pulse(self):
        return np.asarray(
            self.submit(
                "GETLATESTPULSE",
                "d",
                8 * self.numpoints,
                exact_length=True,
            ),
            dtype=float,
        )

    def stop(self):
        self.submit("STOP", "?", 8)


class THzStageController:
    def __init__(self):
        self.device = None
        self.x_channel = None
        self.y_channel = None
        self.thz = None
        self.serial_number = None
        self.lock = threading.Lock()

    def list_stage_serials(self):
        DeviceManagerCLI.BuildDeviceList()
        errors = []
        for argument in (None, "10"):
            try:
                if argument is None:
                    values = DeviceManagerCLI.GetDeviceList()
                else:
                    values = DeviceManagerCLI.GetDeviceList(argument)
                serials = [str(value) for value in values]
                if serials:
                    return sorted(set(serials))
            except Exception as exc:
                errors.append(str(exc))
        print("Could not enumerate Kinesis devices: {}".format("; ".join(errors)))
        return []

    def disconnect_stage(self):
        for channel in (self.x_channel, self.y_channel):
            if channel is None:
                continue
            try:
                channel.StopPolling()
            except Exception:
                pass
        if self.device is not None:
            try:
                self.device.Disconnect()
            except Exception:
                pass
        self.device = None
        self.x_channel = None
        self.y_channel = None
        self.serial_number = None

    def _connect_stage(self, requested_serial, attempts=3):
        available = self.list_stage_serials()
        selected_serial = requested_serial
        if available and requested_serial not in available:
            stage_serials = [serial for serial in available if serial.startswith("10")]
            if len(stage_serials) == 1:
                selected_serial = stage_serials[0]
                print(
                    "Requested stage {} was not visible; using the only detected "
                    "stage {}".format(requested_serial, selected_serial)
                )
            else:
                raise RuntimeError(
                    "Stage serial {} is not visible. Detected Kinesis devices: {}"
                    .format(requested_serial, available)
                )

        errors = []
        for attempt in range(1, attempts + 1):
            device = None
            try:
                DeviceManagerCLI.BuildDeviceList()
                device = BenchtopDCServo.CreateBenchtopDCServo(selected_serial)
                time.sleep(0.25)
                device.Connect(selected_serial)
                time.sleep(0.5)
                return device, selected_serial, available
            except Exception as exc:
                errors.append("attempt {}: {}".format(attempt, exc))
                if device is not None:
                    try:
                        device.Disconnect()
                    except Exception:
                        pass
                time.sleep(1.0)

        raise RuntimeError(
            "Could not connect M30XY stage {}. Detected devices: {}. "
            "Close Kinesis, PicoBot/TARP, the old Flask server, and any other "
            "program using the stage, then retry. Details: {}".format(
                selected_serial,
                available if available else "device enumeration unavailable",
                " | ".join(errors),
            )
        )

    def initialize(
        self,
        serial_number,
        thz_ip,
        thz_port,
        velocity,
        acceleration,
    ):
        if self.device is not None:
            try:
                if not bool(self.device.IsConnected):
                    self.disconnect_stage()
            except Exception:
                pass

        if self.device is None:
            device = None
            x_channel = None
            y_channel = None
            try:
                device, selected_serial, _ = self._connect_stage(serial_number)
                x_channel = device.GetChannel(1)
                y_channel = device.GetChannel(2)
                x_channel.StartPolling(250)
                y_channel.StartPolling(250)
                time.sleep(0.25)
                x_channel.EnableDevice()
                y_channel.EnableDevice()
                time.sleep(0.5)

                if (
                    not x_channel.IsSettingsInitialized()
                    or not y_channel.IsSettingsInitialized()
                ):
                    x_channel.WaitForSettingsInitialized(10000)
                    y_channel.WaitForSettingsInitialized(10000)

                x_channel.LoadMotorConfiguration(x_channel.DeviceID)
                y_channel.LoadMotorConfiguration(y_channel.DeviceID)
            except Exception:
                for channel in (x_channel, y_channel):
                    if channel is not None:
                        try:
                            channel.StopPolling()
                        except Exception:
                            pass
                if device is not None:
                    try:
                        device.Disconnect()
                    except Exception:
                        pass
                raise

            # Commit only after every stage initialization step succeeds.
            self.device = device
            self.x_channel = x_channel
            self.y_channel = y_channel
            self.serial_number = selected_serial
        elif self.serial_number != serial_number:
            print(
                "Stage {} is already initialized; ignoring requested {}".format(
                    self.serial_number, serial_number
                )
            )

        self.set_velocity(velocity, acceleration)
        if self.thz is None:
            self.thz = THz(thz_ip, thz_port)
        return {
            "serial_number": self.serial_number,
            "time_points": int(self.thz.time_axis.size),
        }

    def set_velocity(self, velocity, acceleration):
        for channel in (self.x_channel, self.y_channel):
            params = channel.GetVelocityParams()
            params.Acceleration = Decimal(float(acceleration))
            params.MaxVelocity = Decimal(float(velocity))
            channel.SetVelocityParams(params)

    def _position(self):
        return np.asarray(
            [
                float(str(self.x_channel.Position).replace(",", ".")),
                float(str(self.y_channel.Position).replace(",", ".")),
            ],
            dtype=float,
        )

    def _is_moving(self):
        return bool(
            self.x_channel.Status.IsInMotion or self.y_channel.Status.IsInMotion
        )

    def _stop_movement(self):
        if self.x_channel.Status.IsInMotion:
            self.x_channel.Stop(0)
        if self.y_channel.Status.IsInMotion:
            self.y_channel.Stop(0)
        time.sleep(0.25)

    def _start_move(self, target, tolerance):
        current = self._position()
        moved = False
        if abs(current[0] - target[0]) > tolerance:
            self.x_channel.MoveTo(Decimal(float(target[0])), 0)
            moved = True
        if abs(current[1] - target[1]) > tolerance:
            self.y_channel.MoveTo(Decimal(float(target[1])), 0)
            moved = True
        return moved

    def _wait_for_target(self, target, tolerance, timeout):
        target = np.asarray(target, dtype=float)
        deadline = time.monotonic() + timeout
        last_position = self._position()
        while time.monotonic() < deadline:
            last_position = self._position()
            if np.linalg.norm(last_position - target) <= tolerance:
                return last_position
            if not self._is_moving():
                # Kinesis positions are quantized. Accept a stopped stage within
                # a small bounded margin rather than requiring exact equality.
                stopped_tolerance = max(tolerance, 0.05)
                if np.linalg.norm(last_position - target) <= stopped_tolerance:
                    return last_position
            time.sleep(0.02)
        self._stop_movement()
        raise TimeoutError(
            "Stage did not reach {} within {:.1f}s; last position {}".format(
                target.tolist(), timeout, last_position.tolist()
            )
        )

    def move_to(self, target, tolerance, timeout):
        if self._is_moving():
            self._stop_movement()
        self._start_move(target, tolerance)
        return self._wait_for_target(target, tolerance, timeout)

    def home(self, tolerance=0.05, timeout=30.0):
        return self.move_to([0.0, 0.0], tolerance, timeout)

    def reference(self, averages):
        pulses = [self.thz.record_pulse() for _ in range(averages)]
        samples = np.stack(pulses)
        return samples.mean(axis=0), samples

    def _capture_positioned_pulse(self):
        position_before = self._position()
        pulse = self.thz.record_pulse()
        position_after = self._position()
        return (position_before + position_after) / 2.0, pulse

    def scan_lines(
        self,
        lines,
        tolerance,
        segment_timeout,
        before_move_delay,
        sample_start_delay,
        return_home,
    ):
        lines = np.asarray(lines, dtype=float)
        raw_coords = []
        raw_wfs = []
        raw_line_ids = []
        line_durations = []

        try:
            for line_index, (start, end) in enumerate(lines):
                self.move_to(start, tolerance, segment_timeout)
                if before_move_delay > 0:
                    time.sleep(before_move_delay)

                start_position, start_pulse = self._capture_positioned_pulse()
                line_coords = [start_position]
                line_wfs = [start_pulse]
                line_started = time.monotonic()

                if self._is_moving():
                    self._stop_movement()
                moved = self._start_move(end, tolerance)
                if not moved:
                    raise RuntimeError(
                        "Line {} has no stage movement: start {} end {}".format(
                            line_index, start.tolist(), end.tolist()
                        )
                    )
                if sample_start_delay > 0:
                    time.sleep(sample_start_delay)

                deadline = time.monotonic() + segment_timeout
                while True:
                    position, pulse = self._capture_positioned_pulse()
                    line_coords.append(position)
                    line_wfs.append(pulse)

                    current = self._position()
                    distance = np.linalg.norm(current - end)
                    if distance <= tolerance:
                        break
                    if not self._is_moving() and distance <= max(tolerance, 0.05):
                        break
                    if time.monotonic() >= deadline:
                        self._stop_movement()
                        raise TimeoutError(
                            "Line {} failed at {}; target {}; moving={}".format(
                                line_index,
                                current.tolist(),
                                end.tolist(),
                                self._is_moving(),
                            )
                        )

                end_position, end_pulse = self._capture_positioned_pulse()
                line_coords.append(end_position)
                line_wfs.append(end_pulse)

                line_coords = np.asarray(line_coords, dtype=float)
                line_wfs = np.asarray(line_wfs, dtype=float)
                raw_coords.append(line_coords)
                raw_wfs.append(line_wfs)
                raw_line_ids.append(
                    np.full(line_coords.shape[0], line_index, dtype=np.int32)
                )
                line_durations.append(time.monotonic() - line_started)
                print(
                    "Line {}/{} complete: {} raw pulses".format(
                        line_index + 1, len(lines), line_coords.shape[0]
                    )
                )
        finally:
            if return_home:
                try:
                    self.home()
                except Exception as exc:
                    print("Warning: failed to return home: {}".format(exc))

        return {
            "raw_stage_coords": np.concatenate(raw_coords, axis=0),
            "raw_wfs": np.concatenate(raw_wfs, axis=0),
            "raw_line_ids": np.concatenate(raw_line_ids, axis=0),
            "line_durations": np.asarray(line_durations, dtype=float),
            "time": self.thz.time_axis,
        }


app = Flask(__name__)
controller = THzStageController()


def require_initialized():
    if controller.device is None or controller.thz is None:
        raise RuntimeError("Devices are not initialized; call POST /init first")


@app.errorhandler(Exception)
def handle_error(exc):
    print("Request failed: {}".format(exc))
    return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/health", methods=["GET"])
def health():
    return jsonify(
        {
            "ok": True,
            "stage_initialized": controller.device is not None,
            "thz_initialized": controller.thz is not None,
            "stage_serial": controller.serial_number,
        }
    )


@app.route("/devices", methods=["GET"])
def devices():
    with controller.lock:
        serials = controller.list_stage_serials()
    return jsonify(
        {
            "ok": True,
            "detected_devices": serials,
            "connected_stage": controller.serial_number,
        }
    )


@app.route("/init", methods=["POST"])
def initialize():
    data = request.get_json(silent=True) or {}
    with controller.lock:
        if bool(data.get("force_reconnect", False)):
            controller.disconnect_stage()
        result = controller.initialize(
            serial_number=str(data.get("serial_number", DEFAULT_SERIAL_NUMBER)),
            thz_ip=str(data.get("ip", DEFAULT_THz_IP)),
            thz_port=int(data.get("port", DEFAULT_THz_PORT)),
            velocity=float(data.get("velocity", 2.5)),
            acceleration=float(data.get("acceleration", 45.0)),
        )
    return jsonify({"ok": True, **result})


@app.route("/disconnect", methods=["POST"])
def disconnect():
    with controller.lock:
        controller.disconnect_stage()
    return jsonify({"ok": True})


@app.route("/reference", methods=["POST"])
def reference():
    require_initialized()
    data = request.get_json(silent=True) or {}
    averages = max(1, int(data.get("averages", 1)))
    with controller.lock:
        reference_pulse, samples = controller.reference(averages)
    return jsonify(
        {
            "ok": True,
            "reference": reference_pulse.tolist(),
            "reference_samples": samples.tolist(),
            "time_axis": controller.thz.time_axis.tolist(),
        }
    )


@app.route("/home", methods=["POST"])
def home():
    require_initialized()
    data = request.get_json(silent=True) or {}
    with controller.lock:
        position = controller.home(
            tolerance=float(data.get("position_tolerance", 0.05)),
            timeout=float(data.get("position_timeout", 30.0)),
        )
    return jsonify({"ok": True, "position": position.tolist()})


@app.route("/scan", methods=["POST"])
def scan():
    require_initialized()
    data = request.get_json(force=True)
    lines = np.asarray(data["lines"], dtype=float)
    if lines.ndim != 3 or lines.shape[1:] != (2, 2):
        raise ValueError("lines must have shape num_lines x 2 endpoints x 2 coordinates")
    if not np.all(np.isfinite(lines)):
        raise ValueError("lines contain non-finite coordinates")
    if np.max(np.abs(lines)) > 14.5:
        raise ValueError("Requested scan exceeds the configured +/-14.5 mm safety bound")

    with controller.lock:
        result = controller.scan_lines(
            lines=lines,
            tolerance=float(data.get("position_tolerance", 0.05)),
            segment_timeout=float(data.get("segment_timeout", 30.0)),
            before_move_delay=float(data.get("before_move_delay", 0.25)),
            sample_start_delay=float(data.get("sample_start_delay", 0.25)),
            return_home=bool(data.get("return_home", True)),
        )

    buffer = io.BytesIO()
    np.savez_compressed(buffer, **result)
    return Response(
        buffer.getvalue(),
        mimetype="application/octet-stream",
        headers={"Content-Disposition": "attachment; filename=zigzag_scan.npz"},
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, threaded=True)
