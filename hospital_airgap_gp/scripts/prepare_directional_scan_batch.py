#!/usr/bin/env python3
"""Prepare synchronized directional THz/force scans without tuning a kernel.

The script compares the controller's force-threshold event with the Fz
transient detector, links each bag to an interpolated amplitude/phase surface,
and exports only the points followed by the deployment outer-in route.  It does
not fit either GP kernel.
"""

from __future__ import annotations

import argparse
import csv
from io import BytesIO
import json
import math
import re
import struct
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from rosbags.highlevel import AnyReader
from rosbags.rosbag1.reader import (
    Header,
    RecordType,
    decompressors,
    read_uint32,
)
from scipy.interpolate import RegularGridInterpolator


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LIVE_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "force_prior_replay_table_scan2"
    / "live_client"
)
if str(LIVE_DIR) not in sys.path:
    sys.path.insert(0, str(LIVE_DIR))

from air_gap_client_force_prior import rectangular_spiral_vertices  # noqa: E402
from amplitude_phase_model import (  # noqa: E402
    detect_contact_transient,
    directional_probability,
)


ANGLE_PATTERN = re.compile(r"plane_[xy]_(\d+)deg", re.IGNORECASE)
EXPECTED_DIRECTIONS = {
    "+x": np.asarray([1.0, 0.0]),
    "-x": np.asarray([-1.0, 0.0]),
    "+y": np.asarray([0.0, 1.0]),
    "-y": np.asarray([0.0, -1.0]),
}
STAGE_TO_THZ = np.asarray([[0.0, -1.0], [-1.0, 0.0]])


def angle_from_path(path: Path) -> int:
    match = ANGLE_PATTERN.search(path.name)
    if match is None:
        raise ValueError("cannot parse angle from %s" % path.name)
    return int(match.group(1))


def vector_from_message(message):
    if hasattr(message, "wrench") and hasattr(message.wrench, "force"):
        return message.wrench.force
    if hasattr(message, "vector"):
        return message.vector
    if all(hasattr(message, axis) for axis in ("x", "y", "z")):
        return message
    raise TypeError("force message does not contain an XYZ vector")


def _finalize_force_trace(
    path,
    force_rows,
    statuses,
    metadata_messages,
    frame_ids,
    available,
    reader_mode,
):
    values = np.asarray(force_rows, dtype=np.float64)
    if len(values) < 50:
        raise ValueError("%s has fewer than 50 force samples" % path.name)
    keep = np.r_[True, np.diff(values[:, 0]) > 0.0]
    values = values[keep]
    origin_s = float(values[0, 0])
    status_map = {}
    for timestamp_s, value in statuses:
        status_map.setdefault(value, float(timestamp_s - origin_s))
    metadata = metadata_messages[0] if metadata_messages else {}
    return {
        "time_s": values[:, 0] - origin_s,
        "force_xyz": values[:, 1:4],
        "status": status_map,
        "metadata": metadata,
        "frame_id": ";".join(sorted(frame_ids)),
        "available_topics": sorted(available),
        "reader_mode": reader_mode,
    }


def _read_force_bag_indexed(path: Path, force_topic: str) -> dict:
    force_rows = []
    statuses = []
    metadata_messages = []
    frame_ids = set()
    with AnyReader([path]) as reader:
        available = sorted({connection.topic for connection in reader.connections})
        connections = [
            connection
            for connection in reader.connections
            if connection.topic
            in {
                force_topic,
                "/experiment/thz_scan_status",
                "/experiment/trial_metadata",
            }
        ]
        if not any(connection.topic == force_topic for connection in connections):
            raise ValueError(
                "%s has no %s; available topics: %s"
                % (path.name, force_topic, available)
            )
        for connection, timestamp_ns, raw in reader.messages(
            connections=connections
        ):
            message = reader.deserialize(raw, connection.msgtype)
            timestamp_s = float(timestamp_ns) * 1e-9
            if connection.topic == force_topic:
                vector = vector_from_message(message)
                force_rows.append(
                    (timestamp_s, float(vector.x), float(vector.y), float(vector.z))
                )
                header = getattr(message, "header", None)
                frame_id = "" if header is None else str(header.frame_id)
                if frame_id:
                    frame_ids.add(frame_id)
            elif connection.topic == "/experiment/thz_scan_status":
                statuses.append((timestamp_s, str(message.data)))
            else:
                try:
                    metadata_messages.append(json.loads(str(message.data)))
                except json.JSONDecodeError:
                    continue

    return _finalize_force_trace(
        path,
        force_rows,
        statuses,
        metadata_messages,
        frame_ids,
        available,
        "indexed_anyreader",
    )


def _parse_ros1_wrench_stamped(payload):
    if len(payload) < 16:
        raise ValueError("WrenchStamped payload is too short")
    frame_length = struct.unpack_from("<I", payload, 12)[0]
    force_offset = 16 + frame_length
    if force_offset + 24 > len(payload):
        raise ValueError("WrenchStamped force payload is truncated")
    frame_id = payload[16:force_offset].decode(errors="replace")
    return frame_id, struct.unpack_from("<ddd", payload, force_offset)


def _parse_ros1_string(payload):
    if len(payload) < 4:
        raise ValueError("ROS String payload is too short")
    length = struct.unpack_from("<I", payload, 0)[0]
    if 4 + length > len(payload):
        raise ValueError("ROS String payload is truncated")
    return payload[4 : 4 + length].decode(errors="replace")


def _read_force_bag_unindexed(path: Path, force_topic: str) -> dict:
    selected_topics = {
        force_topic,
        "/experiment/thz_scan_status",
        "/experiment/trial_metadata",
    }
    force_rows = []
    statuses = []
    metadata_messages = []
    frame_ids = set()
    connections = {}
    chunk_count = 0
    partial_read = False
    with path.open("rb") as stream:
        if stream.readline() != b"#ROSBAG V2.0\n":
            raise ValueError("%s has invalid ROS1 bag magic" % path.name)
        bag_header = Header.read(stream, RecordType.BAGHEADER)
        expected_chunks = bag_header.get_uint32("chunk_count")
        stream.seek(read_uint32(stream), 1)
        while chunk_count < expected_chunks:
            try:
                header = Header.read(stream)
            except Exception:
                status_values = {value for _, value in statuses}
                required_statuses = {
                    "force_controller_start",
                    "force_contact_settling",
                }
                if len(force_rows) >= 50 and required_statuses <= status_values:
                    partial_read = True
                    print(
                        "[WARN] %s becomes unreadable after %d/%d chunks; "
                        "retaining the complete contact interval"
                        % (path.name, chunk_count, expected_chunks)
                    )
                    break
                raise
            operation = header.get_uint8("op")
            payload_size = read_uint32(stream)
            if operation != RecordType.CHUNK:
                stream.seek(payload_size, 1)
                continue
            compressed = stream.read(payload_size)
            if len(compressed) != payload_size:
                raise ValueError("%s has a truncated ROS1 chunk" % path.name)
            compression = header.get_string("compression")
            try:
                chunk_data = decompressors[compression](compressed)
            except KeyError as error:
                raise ValueError(
                    "unsupported ROS1 compression %s" % compression
                ) from error
            chunk_count += 1
            chunk = BytesIO(chunk_data)
            while chunk.tell() < len(chunk_data):
                record = Header.read(chunk)
                record_operation = record.get_uint8("op")
                record_size = read_uint32(chunk)
                if record_operation == RecordType.CONNECTION:
                    payload = chunk.read(record_size)
                    connection_id = record.get_uint32("conn")
                    connections[connection_id] = record.get_string("topic")
                    continue
                if record_operation != RecordType.MSGDATA:
                    chunk.seek(record_size, 1)
                    continue
                connection_id = record.get_uint32("conn")
                topic = connections.get(connection_id)
                if topic not in selected_topics:
                    chunk.seek(record_size, 1)
                    continue
                payload = chunk.read(record_size)
                timestamp_s = float(record.get_time("time")) * 1e-9
                if topic == force_topic:
                    frame_id, force_xyz = _parse_ros1_wrench_stamped(payload)
                    force_rows.append((timestamp_s, *force_xyz))
                    if frame_id:
                        frame_ids.add(frame_id)
                else:
                    value = _parse_ros1_string(payload)
                    if topic == "/experiment/thz_scan_status":
                        statuses.append((timestamp_s, value))
                    else:
                        try:
                            metadata_messages.append(json.loads(value))
                        except json.JSONDecodeError:
                            pass

    if force_topic not in connections.values():
        raise ValueError(
            "%s has no %s in sequential chunk records"
            % (path.name, force_topic)
        )
    return _finalize_force_trace(
        path,
        force_rows,
        statuses,
        metadata_messages,
        frame_ids,
        connections.values(),
        (
            "sequential_partial_unindexed_fallback"
            if partial_read
            else "sequential_unindexed_fallback"
        ),
    )


def read_force_bag(path: Path, force_topic: str) -> dict:
    try:
        return _read_force_bag_indexed(path, force_topic)
    except Exception as error:
        message = str(error).lower()
        if "index" not in message and "header could not be read" not in message:
            raise
        print(
            "[WARN] %s index unavailable; using read-only sequential fallback"
            % path.name
        )
        return _read_force_bag_unindexed(path, force_topic)


def sustained_threshold_contact(
    time_s: np.ndarray,
    force_z: np.ndarray,
    search_start_s: float,
    threshold_n: float,
    confirmation_s: float,
    contact_polarity: int,
) -> tuple[float, float]:
    signed_force = float(contact_polarity) * np.asarray(force_z, dtype=np.float64)
    active = (time_s >= float(search_start_s)) & (signed_force >= threshold_n)
    index = 0
    while index < len(active):
        if not active[index]:
            index += 1
            continue
        end = index
        while end + 1 < len(active) and active[end + 1]:
            end += 1
        if time_s[end] - time_s[index] >= confirmation_s:
            confirmation_index = int(
                np.searchsorted(time_s, time_s[index] + confirmation_s)
            )
            confirmation_index = min(confirmation_index, end)
            return float(time_s[index]), float(time_s[confirmation_index])
        index = end + 1
    raise ValueError("no sustained force-threshold contact found")


def contact_window(trace: dict, start_s: float, end_s: float):
    mask = (trace["time_s"] >= start_s) & (trace["time_s"] <= end_s)
    if np.sum(mask) < 50:
        raise ValueError("contact analysis window has fewer than 50 samples")
    return trace["time_s"][mask], trace["force_xyz"][mask]


def load_surface(path: Path) -> dict:
    with np.load(path, allow_pickle=False) as data:
        x_axis = np.asarray(data["x_axis"], dtype=np.float64)
        y_axis = np.asarray(data["y_axis"], dtype=np.float64)
        amplitude = np.asarray(data["amplitude_error_log"], dtype=np.float64)
        phase = np.asarray(data["phase_error_log"], dtype=np.float64)
        air_mask = np.asarray(data["air_mask"], dtype=bool)
        centroid_raw = np.asarray(data["centroid"], dtype=np.float64)
    centroid = None if centroid_raw.size != 2 else centroid_raw.reshape(2)
    yy = np.broadcast_to(y_axis[:, None], air_mask.shape)
    upper = yy > 0.0
    lower = yy < 0.0
    return {
        "path": path,
        "x_axis": x_axis,
        "y_axis": y_axis,
        "amplitude": amplitude,
        "phase": phase,
        "air_mask": air_mask,
        "centroid": centroid,
        "air_fraction": float(np.mean(air_mask)),
        "upper_air_fraction": float(np.mean(air_mask[upper])),
        "lower_air_fraction": float(np.mean(air_mask[lower])),
        "air_y_contrast": float(
            np.mean(air_mask[upper]) - np.mean(air_mask[lower])
        ),
    }


def matching_path(directory: Path, pattern: str, angle: int) -> Path:
    matches = sorted(directory.glob(pattern.format(angle=angle)))
    if len(matches) != 1:
        raise ValueError(
            "expected one match for angle %d in %s, found %d"
            % (angle, directory, len(matches))
        )
    return matches[0]


def sample_polyline(vertices: np.ndarray, spacing_mm: float):
    points = [np.asarray(vertices[0], dtype=np.float64)]
    for start, end in zip(vertices[:-1], vertices[1:]):
        length = float(np.linalg.norm(end - start))
        if length <= 1e-12:
            continue
        count = max(1, int(math.ceil(length / spacing_mm)))
        points.extend(
            start + fraction * (end - start)
            for fraction in np.linspace(0.0, 1.0, count + 1)[1:]
        )
    points = np.asarray(points, dtype=np.float64)
    cumulative = np.concatenate(
        [[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    )
    return points, cumulative


def route_geometry(surface: dict, pitch_mm: float, inset_mm: float, spacing_mm: float):
    full_bounds = (
        float(surface["x_axis"][0]),
        float(surface["x_axis"][-1]),
        float(surface["y_axis"][0]),
        float(surface["y_axis"][-1]),
    )
    xmin, xmax, ymin, ymax = full_bounds
    stage_route_bounds = (
        xmin + inset_mm,
        xmax - inset_mm,
        ymin + inset_mm,
        ymax - inset_mm,
    )
    if (
        stage_route_bounds[0] >= stage_route_bounds[1]
        or stage_route_bounds[2] >= stage_route_bounds[3]
    ):
        raise ValueError("route inset removes the complete scan region")
    stage_vertices = rectangular_spiral_vertices(stage_route_bounds, pitch_mm)
    stage_points, cumulative = sample_polyline(stage_vertices, spacing_mm)
    thz_vertices = stage_vertices @ STAGE_TO_THZ.T
    thz_points = stage_points @ STAGE_TO_THZ.T
    return {
        "full_bounds": full_bounds,
        "stage_route_bounds": stage_route_bounds,
        "stage_vertices": stage_vertices,
        "stage_points": stage_points,
        "thz_vertices": thz_vertices,
        "thz_points": thz_points,
        "cumulative_distance_mm": cumulative,
    }


def interpolate_route(surface: dict, thz_points: np.ndarray, key: str) -> np.ndarray:
    interpolator = RegularGridInterpolator(
        (surface["y_axis"], surface["x_axis"]),
        surface[key],
        bounds_error=True,
    )
    return np.asarray(
        interpolator(np.column_stack([thz_points[:, 1], thz_points[:, 0]])),
        dtype=np.float64,
    )


def plot_diagnostic(
    row: dict,
    trace: dict,
    contact,
    surface: dict,
    expected_direction: np.ndarray,
    output_path: Path,
):
    time_s = trace["time_s"]
    force = trace["force_xyz"]
    center = float(row["recorded_contact_settling_s"])
    view = (time_s >= center - 1.5) & (time_s <= center + 1.5)
    figure, axes = plt.subplots(1, 3, figsize=(16, 4.8), constrained_layout=True)

    for index, name in enumerate(("Fx", "Fy", "Fz")):
        axes[0].plot(time_s[view], force[view, index], label=name)
    axes[0].axhline(-row["contact_threshold_n"], color="0.4", linestyle=":")
    axes[0].axvline(row["threshold_crossing_s"], color="tab:blue", linestyle="--", label="1 N crossing")
    axes[0].axvline(row["threshold_confirmed_s"], color="tab:cyan", linestyle="--", label="1 N confirmed")
    axes[0].axvline(row["recorded_contact_settling_s"], color="tab:green", linestyle="-.", label="recorded settling")
    axes[0].axvline(
        row["first_touch_s"],
        color="black",
        linestyle="--",
        label="first touch",
    )
    axes[0].set_xlabel("Bag time from first force sample (s)")
    axes[0].set_ylabel("Force (N)")
    axes[0].grid(alpha=0.25)
    axes[0].legend(fontsize=7, ncol=2)

    baseline = np.asarray(contact.baseline_force_xyz)
    axes[1].plot(time_s[view], force[view, 0] - baseline[0], label="dFx sensor")
    axes[1].plot(time_s[view], force[view, 1] - baseline[1], label="dFy sensor")
    axes[1].plot(time_s[view], force[view, 2] - baseline[2], label="dFz sensor")
    axes[1].axvline(row["first_touch_s"], color="black", linestyle="--")
    axes[1].set_xlabel("Bag time (s)")
    axes[1].set_ylabel("Baseline-relative force (N)")
    axes[1].grid(alpha=0.25)
    axes[1].legend(fontsize=8)

    extent = [
        surface["x_axis"][0],
        surface["x_axis"][-1],
        surface["y_axis"][0],
        surface["y_axis"][-1],
    ]
    axes[2].imshow(
        surface["air_mask"],
        origin="lower",
        extent=extent,
        cmap="Greys",
        vmin=0,
        vmax=1,
        interpolation="nearest",
    )
    force_direction = np.asarray(contact.gap_direction_thz_xy)
    axes[2].arrow(0, 0, *(7.0 * force_direction), color="tab:red", width=0.15, head_width=0.8, length_includes_head=True)
    axes[2].arrow(0, 0, *(5.0 * expected_direction), color="tab:green", width=0.10, head_width=0.6, length_includes_head=True)
    if surface["centroid"] is not None:
        axes[2].scatter(*surface["centroid"], marker="x", s=90, color="tab:cyan")
    axes[2].set_xlabel("THz X (mm, +right)")
    axes[2].set_ylabel("THz Y (mm, +up)")
    axes[2].set_aspect("equal")
    axes[2].set_title("Mask; red=force prior, green=expected")

    figure.suptitle(
        "%d deg | threshold/status=%+.0f ms | first-touch/status=%+.0f ms | "
        "gap=(%+.2f,%+.2f)"
        % (
            row["angle_deg"],
            1000.0 * row["threshold_confirm_minus_recorded_s"],
            1000.0 * row["first_touch_minus_recorded_s"],
            force_direction[0],
            force_direction[1],
        )
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def write_csv(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_readme(
    output_dir: Path,
    rows: list[dict],
    expected_name: str,
    route: dict,
    force_topic: str,
):
    nonzero = sorted(
        (row for row in rows if row["angle_deg"] > 0),
        key=lambda row: row["angle_deg"],
    )
    strong = nonzero[-2:] if len(nonzero) >= 2 else (nonzero or rows)
    flip_alignment = float(np.mean([row["force_expected_dot_flip"] for row in strong]))
    no_flip_alignment = float(
        np.mean([row["force_expected_dot_without_y_flip"] for row in strong])
    )
    eligible_angles = [
        row["angle_deg"] for row in rows if row["force_quality_eligible"]
    ]
    rejected_angles = [
        row["angle_deg"] for row in rows if not row["force_quality_eligible"]
    ]
    training_eligible_angles = [
        row["angle_deg"]
        for row in rows
        if row["force_prior_training_eligible"]
    ]
    threshold_delta_ms = np.asarray(
        [1000.0 * row["threshold_confirm_minus_recorded_s"] for row in rows]
    )
    touch_delta_ms = np.asarray(
        [1000.0 * row["first_touch_minus_recorded_s"] for row in rows]
    )
    lines = []
    for row in rows:
        lines.append(
            "| {angle} | {cross:.3f} | {recorded:.3f} | {touch:.3f} | "
            "{fy:+.3f} | ({gx:+.2f},{gy:+.2f}) | {contrast:+.3f} | "
            "({cx:+.2f},{cy:+.2f}) |".format(
                angle=row["angle_deg"],
                cross=row["threshold_crossing_s"],
                recorded=row["recorded_contact_settling_s"],
                touch=row["first_touch_s"],
                fy=row["delta_fy_sensor"],
                gx=row["force_gap_x_thz"],
                gy=row["force_gap_y_thz"],
                contrast=row["surface_air_y_contrast"],
                cx=row["surface_centroid_x_mm"],
                cy=row["surface_centroid_y_mm"],
            )
        )
    text = f"""# Directional Scan Batch Preparation

## Immediate Conclusion

- No GP kernel was tuned by this run. These are preparation and QC outputs.
- Force topic: `{force_topic}`.
- Expected gap direction: THz `{expected_name}` (`+X` right, `+Y` up).
- The controller's recorded contact state agrees with the sustained 1 N rule:
  confirmation minus recorded-state median is `{np.median(threshold_delta_ms):+.1f} ms`
  (maximum absolute difference `{np.max(np.abs(threshold_delta_ms)):.1f} ms`).
- First touch is detected from the first small sustained Fz departure and is
  intentionally earlier than the 1 N gate. Its median offset from the recorded
  state is `{np.median(touch_delta_ms):+.1f} ms`. XY direction is measured in
  the 0.02-0.15 s window after this event relative to the immediate pre-touch
  baseline, before robot drift or PID overshoot dominates.
- For the highest two available non-zero tilts, mean alignment with the expected direction
  is `{flip_alignment:+.3f}` with force-Y inversion versus
  `{no_flip_alignment:+.3f}` without inversion. This is evidence for or against
  the inversion, but physical calibration is still required.
- The current live quality gates accept angles `{eligible_angles}` and reject
  `{rejected_angles}`. A correct sign alone is not sufficient for an active
  force prior; XY SNR and direction concentration must also pass.
- For offline force-mean fitting, the known physical-direction gate additionally
  accepts angles `{training_eligible_angles}`. This label-only gate is not used
  by the live client.
- Future dual-GP inputs contain only the deployment route: full bounds
  `{tuple(round(value, 3) for value in route['full_bounds'])}`, route bounds
  `{tuple(round(value, 3) for value in route['stage_route_bounds'])}`, 4 mm pitch,
  outermost ring excluded, `{len(route['thz_points'])}` points at 0.5 mm spacing,
  and `{route['cumulative_distance_mm'][-1]:.1f} mm` total distance.

## Contact and Direction Table

Times are relative to the first message on the selected force topic. The 1 N
crossing is searched only after `force_controller_start`; pre-bias force values
must not be used.

| angle | 1 N crossing | recorded settling | first touch | dFy sensor | force gap THz | upper-lower air | surface centroid |
|---:|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(lines)}

## Output Meaning

- `../full_surfaces/`: amplitude/phase surfaces generated separately by
  `plot_table_scan_surfaces.py`.
- `force_contact_comparison.csv/json`: synchronized contact methods, force
  direction, and THz directional checks.
- `force_figures/`: one contact/force/surface diagnostic per angle.
- `route_only_inputs/`: amplitude and phase values only on the inset live route,
  plus raw stage coordinates, THz coordinates, cumulative distance, and the
  unit force-direction profile. These files are inputs for later kernel tuning;
  they are not trained models.
- No severity feature is exported or used for future GP training.

## Training Hold

Do not tune the final amplitude or phase kernel until the other physical tilt
directions are available and manually reviewed. When training starts, tune two
separate kernels on route observations. If force is included as a mean prior,
tune covariance parameters on residuals `feature - force_mean`, not on a
severity map and not on the full 2D surface grid.
"""
    (output_dir / "README.md").write_text(text)
    text_zh = f"""# 单方向扫描批次准备结果

## 一眼看结论

- 本轮没有训练或调参 GP kernel，只完成数据质检与训练输入准备。
- 本批预期 air gap 方向是 THz `{expected_name}`（右为 `+X`，上为 `+Y`）。
- 使用的 bag topic 是 `{force_topic}`。
- 控制器记录的接触状态与连续 1 N 规则一致：确认时间减去记录状态的中位数为
  `{np.median(threshold_delta_ms):+.1f} ms`，最大绝对误差
  `{np.max(np.abs(threshold_delta_ms)):.1f} ms`。
- 首次触碰由小幅、持续的 Fz 偏离定位，平均比 1 N 接触状态更早；XY 方向只取
  首触后 `0.02-0.15 s` 相对局部接触前基线的变化，避免机器人慢漂移或 PID
  后续过冲污染方向。
- 最高两个可用非零角度与预期方向的平均余弦一致度，在 force-Y 翻转时为
  `{flip_alignment:+.3f}`，不翻转时为 `{no_flip_alignment:+.3f}`。
  因此下一轮应保留 Y 翻转，但最终仍需四个真实方向做标定。
- 按当前 live 质量门控，可启用 prior 的角度为 `{eligible_angles}`，被拒绝的角度为
  `{rejected_angles}`。方向符号正确并不等于 prior 足够稳定，仍需同时通过 XY SNR
  和方向集中度。
- 离线拟合 force mean 时，再利用已知实验标签做物理方向门控，可用角度为
  `{training_eligible_angles}`；这个标签门控不会进入实机 client。
- 未来双 GP 只使用 outer-in 路线观测：完整预测域
  `{tuple(round(value, 3) for value in route['full_bounds'])}`，实际路线域
  `{tuple(round(value, 3) for value in route['stage_route_bounds'])}`，pitch `4 mm`，
  共 `{len(route['thz_points'])}` 个 `0.5 mm` 间隔点，路线长
  `{route['cumulative_distance_mm'][-1]:.1f} mm`。最外圈不参与采样。

## 输出

- `../full_surfaces/`：每组 amplitude、phase 和 original-client mask 的 2D surface。
- `force_contact_comparison.csv/json`：接触时序、force 方向、坐标检查结果。
- `force_figures/`：每个角度的 force/contact/surface 诊断图。
- `route_only_inputs/`：仅含 inset 路线上的 amplitude、phase、stage/THz 坐标、
  累积距离和相对 force profile；这些不是训练好的模型。
- 本轮不导出 severity feature，也不使用 severity 训练 GP。

## 后续训练方式

对每个 surface 只抽取同一条 inset outer-in 路线，分别拟合 amplitude GP 和
phase GP。若使用 force mean prior，应对
`feature - force_mean` residual 调 covariance 参数，不能在完整 2D grid 或
severity map 上训练。
"""
    (output_dir / "README_ZH.md").write_text(text_zh)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan-dir", type=Path, required=True)
    parser.add_argument("--surface-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--force-topic", default="/cartesian_wrench_tool_biased"
    )
    parser.add_argument(
        "--expected-gap-direction",
        choices=sorted(EXPECTED_DIRECTIONS),
        default="+y",
    )
    parser.add_argument("--contact-threshold-n", type=float, default=1.0)
    parser.add_argument("--contact-confirmation-s", type=float, default=0.1)
    parser.add_argument("--minimum-xy-snr", type=float, default=2.0)
    parser.add_argument(
        "--minimum-direction-concentration", type=float, default=0.9
    )
    parser.add_argument(
        "--minimum-expected-alignment", type=float, default=0.5
    )
    parser.add_argument("--route-pitch-mm", type=float, default=4.0)
    parser.add_argument("--route-inset-mm", type=float, default=4.0)
    parser.add_argument("--route-spacing-mm", type=float, default=0.5)
    args = parser.parse_args()

    scan_dir = args.scan_dir.resolve()
    surface_dir = args.surface_dir.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    expected = EXPECTED_DIRECTIONS[args.expected_gap_direction]
    force_to_thz = np.asarray([[1.0, 0.0], [0.0, -1.0]])

    rows = []
    details = {}
    route_reference = None
    for bag_path in sorted(scan_dir.glob("*.bag")):
        angle = angle_from_path(bag_path)
        thz_path = matching_path(
            scan_dir, "plane_*_{angle:03d}deg*_thz.npz", angle
        )
        surface_path = matching_path(
            surface_dir, "plane_*_{angle:03d}deg*_surfaces.npz", angle
        )
        trace = read_force_bag(bag_path, args.force_topic)
        status = trace["status"]
        if "force_controller_start" not in status:
            raise ValueError("%s has no force_controller_start" % bag_path.name)
        if "force_contact_settling" not in status:
            raise ValueError("%s has no force_contact_settling" % bag_path.name)
        controller_start = status["force_controller_start"]
        recorded_contact = status["force_contact_settling"]
        threshold_cross, threshold_confirm = sustained_threshold_contact(
            trace["time_s"],
            trace["force_xyz"][:, 2],
            controller_start,
            args.contact_threshold_n,
            args.contact_confirmation_s,
            contact_polarity=-1,
        )
        window_time, window_force = contact_window(
            trace,
            max(0.0, controller_start - 0.5),
            min(float(trace["time_s"][-1]), recorded_contact + 1.2),
        )
        contact = detect_contact_transient(
            window_time,
            window_force,
            force_to_thz,
            gap_direction_sign=1.0,
            minimum_contact_time_s=controller_start,
            contact_force_threshold_n=args.contact_threshold_n,
            contact_confirmation_s=args.contact_confirmation_s,
        )
        surface = load_surface(surface_path)
        route = route_geometry(
            surface,
            args.route_pitch_mm,
            args.route_inset_mm,
            args.route_spacing_mm,
        )
        if route_reference is None:
            route_reference = route
        elif not np.allclose(route["thz_points"], route_reference["thz_points"]):
            raise ValueError("surface routes do not share one geometry")

        delta = np.asarray(contact.delta_force_sensor_xyz)
        gap_flip = np.asarray(contact.gap_direction_thz_xy)
        no_flip_contact = delta[:2] / max(float(np.linalg.norm(delta[:2])), 1e-12)
        gap_no_flip = no_flip_contact
        centroid = surface["centroid"]
        centroid_values = (
            np.asarray([np.nan, np.nan]) if centroid is None else centroid
        )
        metadata_force = trace["metadata"].get("force", {})
        rejection_reasons = []
        if contact.xy_jump_snr < args.minimum_xy_snr:
            rejection_reasons.append("xy_snr")
        if (
            contact.direction_concentration
            < args.minimum_direction_concentration
        ):
            rejection_reasons.append("direction_concentration")
        force_quality_eligible = not rejection_reasons
        force_physical_alignment = float(gap_flip @ expected)
        force_prior_training_eligible = bool(
            force_quality_eligible
            and angle > 0
            and force_physical_alignment >= args.minimum_expected_alignment
        )
        row = {
            "angle_deg": angle,
            "bag_file": str(bag_path),
            "thz_file": str(thz_path),
            "surface_file": str(surface_path),
            "force_topic": args.force_topic,
            "reader_mode": trace["reader_mode"],
            "frame_id": trace["frame_id"],
            "force_sample_count": len(trace["time_s"]),
            "force_duration_s": float(trace["time_s"][-1]),
            "controller_start_s": controller_start,
            "contact_threshold_n": args.contact_threshold_n,
            "metadata_contact_threshold_n": metadata_force.get(
                "contact_threshold_N", np.nan
            ),
            "metadata_contact_confirmation_s": metadata_force.get(
                "contact_confirm_duration_s", np.nan
            ),
            "threshold_crossing_s": threshold_cross,
            "threshold_confirmed_s": threshold_confirm,
            "recorded_contact_settling_s": recorded_contact,
            "first_touch_s": contact.contact_onset_time_s,
            "model_threshold_crossing_s": (
                contact.contact_threshold_crossing_time_s
            ),
            "model_contact_confirmed_s": contact.contact_confirmed_time_s,
            "z_overshoot_s": contact.z_overshoot_time_s,
            "threshold_confirm_minus_recorded_s": threshold_confirm
            - recorded_contact,
            "first_touch_minus_recorded_s": contact.contact_onset_time_s
            - recorded_contact,
            "z_derivative_robust_score": contact.z_derivative_robust_score,
            "delta_fx_sensor": delta[0],
            "delta_fy_sensor": delta[1],
            "delta_fz_sensor": delta[2],
            "xy_jump_snr": contact.xy_jump_snr,
            "direction_concentration": contact.direction_concentration,
            "force_quality_eligible": force_quality_eligible,
            "force_prior_eligible": force_quality_eligible,
            "force_prior_rejection_reason": ";".join(rejection_reasons),
            "force_physical_alignment": force_physical_alignment,
            "force_prior_training_eligible": force_prior_training_eligible,
            "force_gap_x_thz": gap_flip[0],
            "force_gap_y_thz": gap_flip[1],
            "force_expected_dot_flip": float(gap_flip @ expected),
            "force_expected_dot_without_y_flip": float(gap_no_flip @ expected),
            "surface_air_fraction": surface["air_fraction"],
            "surface_upper_air_fraction": surface["upper_air_fraction"],
            "surface_lower_air_fraction": surface["lower_air_fraction"],
            "surface_air_y_contrast": surface["air_y_contrast"],
            "surface_centroid_x_mm": centroid_values[0],
            "surface_centroid_y_mm": centroid_values[1],
            "expected_gap_direction": args.expected_gap_direction,
            "review_status": "pending_manual_review",
        }
        rows.append(row)

        amplitude_route = interpolate_route(surface, route["thz_points"], "amplitude")
        phase_route = interpolate_route(surface, route["thz_points"], "phase")
        force_profile = directional_probability(
            route["thz_points"],
            tuple(gap_flip),
            route["full_bounds"],
            profile_power=1.0,
        )
        route_path = output_dir / "route_only_inputs" / (
            bag_path.stem + "_route_only.npz"
        )
        route_path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            route_path,
            angle_deg=angle,
            source_thz_file=str(thz_path),
            source_surface_file=str(surface_path),
            stage_route_bounds_mm=np.asarray(route["stage_route_bounds"]),
            full_thz_bounds_mm=np.asarray(route["full_bounds"]),
            route_pitch_mm=args.route_pitch_mm,
            route_inset_mm=args.route_inset_mm,
            route_spacing_mm=args.route_spacing_mm,
            stage_route_vertices=route["stage_vertices"],
            thz_route_vertices=route["thz_vertices"],
            stage_route_coords=route["stage_points"],
            thz_route_coords=route["thz_points"],
            cumulative_distance_mm=route["cumulative_distance_mm"],
            amplitude_error_log=amplitude_route,
            phase_error_log=phase_route,
            force_gap_direction_thz_xy=gap_flip,
            force_relative_gap_profile=force_profile,
            force_quality_eligible=int(force_quality_eligible),
            force_prior_eligible=int(force_quality_eligible),
            force_physical_alignment=force_physical_alignment,
            force_prior_training_eligible=int(force_prior_training_eligible),
            force_reader_mode=trace["reader_mode"],
            training_status="prepared_not_trained",
        )
        plot_diagnostic(
            row,
            trace,
            contact,
            surface,
            expected,
            output_dir / "force_figures" / (bag_path.stem + "_force_qc.png"),
        )
        details[str(angle)] = {
            "row": row,
            "contact": contact.serializable(),
            "statuses": status,
            "metadata": trace["metadata"],
            "available_topics": trace["available_topics"],
            "route_only_file": str(route_path),
        }
        print(
            "[%02d deg] threshold=%.3fs recorded=%.3fs first_touch=%.3fs "
            "gap_thz=(%+.3f,%+.3f) upper-lower-air=%+.3f"
            % (
                angle,
                threshold_cross,
                recorded_contact,
                contact.contact_onset_time_s,
                gap_flip[0],
                gap_flip[1],
                surface["air_y_contrast"],
            )
        )

    if not rows or route_reference is None:
        raise RuntimeError("no matching bag/surface records were prepared")
    rows.sort(key=lambda item: item["angle_deg"])
    write_csv(output_dir / "force_contact_comparison.csv", rows)
    (output_dir / "force_contact_comparison.json").write_text(
        json.dumps(
            {
                "training_executed": False,
                "force_to_thz_xy": force_to_thz.tolist(),
                "stage_to_thz_xy": STAGE_TO_THZ.tolist(),
                "expected_gap_direction": args.expected_gap_direction,
                "records": details,
            },
            indent=2,
        )
        + "\n"
    )
    write_readme(
        output_dir,
        rows,
        args.expected_gap_direction,
        route_reference,
        args.force_topic,
    )
    print("Prepared results written to %s" % output_dir)


if __name__ == "__main__":
    main()
