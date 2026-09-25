#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import ast
import numpy as np
import rosbag


def _read_txt_1or2col(path: str) -> np.ndarray:
    """
    读取 txt，支持：
    - 1 列：只有 value
    - 2 列：t_ros_sec value
    返回 ndarray (N, C)
    """
    arr = np.loadtxt(path)
    if arr.ndim == 1:
        # 只有一行时，loadtxt 可能返回 (C,)；统一成 (1, C)
        arr = arr.reshape(1, -1)
    return arr


def _parse_time_axis_line(line: str):
    """
    支持：
    - "# time_axis=[...]"
    - "[...]"
    """
    s = line.strip()
    if not s:
        return None
    if s.startswith("#"):
        if "time_axis" in s and "=" in s:
            s = s.split("=", 1)[1].strip()
        else:
            return None
    try:
        v = ast.literal_eval(s)
        arr = np.array(v, dtype=float)
        return arr
    except Exception:
        return None


def _parse_pulse_line(line: str):
    """
    支持两种 pulse 行：
    1) "t_ros_sec [list]"
    2) "[list]"
    返回 (t_or_none, pulse_array_or_none)
    """
    s = line.strip()
    if not s:
        return None, None

    # 尝试模式1：开头是时间戳
    # 注意：时间戳一般是 "1770...."
    parts = s.split(" ", 1)
    if len(parts) == 2:
        t_str, rest = parts[0], parts[1].strip()
        try:
            t_val = float(t_str)
            pulse = np.array(ast.literal_eval(rest), dtype=float)
            return t_val, pulse
        except Exception:
            pass

    # 模式2：整行就是 list
    try:
        pulse = np.array(ast.literal_eval(s), dtype=float)
        return None, pulse
    except Exception:
        return None, None


def _load_thz_txt(base_name: str, home: str):
    force_txt = os.path.join(home, "Recordings", "Force", f"Force_{base_name}.txt")
    pos_txt   = os.path.join(home, "Recordings", "Position", f"Position_{base_name}.txt")
    pulse_txt = os.path.join(home, "Recordings", "Pulse", f"Pulse_{base_name}.txt")
    time_txt  = os.path.join(home, "Recordings", "Time", f"Time_{base_name}.txt")

    for p in [force_txt, pos_txt, pulse_txt, time_txt]:
        if not os.path.exists(p):
            raise FileNotFoundError(p)

    force_arr = _read_txt_1or2col(force_txt)
    pos_arr   = _read_txt_1or2col(pos_txt)
    time_arr  = _read_txt_1or2col(time_txt)

    # Force / Position：期望是两列 [t_ros_sec, value]
    # 如果只有一列，就用 time.txt 的 t_ros_sec 兜底对齐
    thz_time_ros = None
    thz_time_rel = None

    if time_arr.shape[1] >= 2:
        thz_time_ros = time_arr[:, 0].astype(float)
        thz_time_rel = time_arr[:, 1].astype(float)
    elif time_arr.shape[1] == 1:
        # 只有一列：把它当作 t_rel，没有 t_ros
        thz_time_ros = None
        thz_time_rel = time_arr[:, 0].astype(float)
    else:
        raise RuntimeError(f"Invalid time file columns: {time_arr.shape}")

    def _extract_t_and_val(arr, name):
        if arr.shape[1] >= 2:
            t = arr[:, 0].astype(float)
            v = arr[:, 1].astype(float)
            return t, v
        elif arr.shape[1] == 1:
            # 只有 value：用 time_ros 兜底
            if thz_time_ros is None:
                raise RuntimeError(f"{name} has 1 col but time_ros unavailable.")
            v = arr[:, 0].astype(float)
            if len(v) != len(thz_time_ros):
                raise RuntimeError(f"{name} length != time length ({len(v)} vs {len(thz_time_ros)})")
            return thz_time_ros.copy(), v
        else:
            raise RuntimeError(f"{name} invalid columns: {arr.shape}")

    thz_force_t, thz_force = _extract_t_and_val(force_arr, "force")
    thz_position_t, thz_position = _extract_t_and_val(pos_arr, "position")

    # 如果 time.txt 没给 t_ros_sec，则用 force 的时间当主时间轴
    if thz_time_ros is None:
        thz_time_ros = thz_force_t.copy()
        thz_time_rel = np.full_like(thz_time_ros, np.nan, dtype=float)

    # Pulse：读第一行 time_axis；后续每行 pulse
    with open(pulse_txt, "r") as f:
        lines = [ln.strip() for ln in f.readlines() if ln.strip()]

    if len(lines) == 0:
        raise RuntimeError("Pulse file is empty")

    time_axis = _parse_time_axis_line(lines[0])
    if time_axis is None:
        # 如果第一行解析不出 time_axis，就认为没有 time_axis
        time_axis = np.array([], dtype=float)
        pulse_lines = lines
    else:
        pulse_lines = lines[1:]

    pulse_t = []
    pulse_list = []

    for ln in pulse_lines:
        t_val, pulse = _parse_pulse_line(ln)
        if pulse is None:
            continue
        pulse_list.append(pulse)
        pulse_t.append(t_val if t_val is not None else np.nan)

    if len(pulse_list) == 0:
        # 允许没有 pulse，但这样 merged 的 pulse 就空
        thz_pulse = np.zeros((0, 0), dtype=float)
        thz_pulse_t = np.array([], dtype=float)
    else:
        thz_pulse = np.vstack(pulse_list)
        thz_pulse_t = np.array(pulse_t, dtype=float)

        # 如果 pulse 行没有时间戳（全是 nan），用 thz_time_ros 当 pulse 的时间轴
        if np.all(np.isnan(thz_pulse_t)):
            # 理想情况下 pulse 数量应和 time_ros 相同；如果不等，我们截断到最小长度
            n = min(len(thz_time_ros), thz_pulse.shape[0])
            thz_pulse = thz_pulse[:n, :]
            thz_pulse_t = thz_time_ros[:n].copy()

    # 统一排序：所有 thz 时间轴按升序
    order = np.argsort(thz_time_ros)
    thz_time_ros = thz_time_ros[order]
    thz_time_rel = thz_time_rel[order]

    # force/pos 也按各自时间排序
    f_order = np.argsort(thz_force_t)
    thz_force_t = thz_force_t[f_order]
    thz_force = thz_force[f_order]

    p_order = np.argsort(thz_position_t)
    thz_position_t = thz_position_t[p_order]
    thz_position = thz_position[p_order]

    # pulse 按 pulse_t 排序（通常就是 time_ros）
    if len(thz_pulse_t) > 0:
        pu_order = np.argsort(thz_pulse_t)
        thz_pulse_t = thz_pulse_t[pu_order]
        thz_pulse = thz_pulse[pu_order, :]

    return {
        "thz_time_ros": thz_time_ros,
        "thz_time_rel": thz_time_rel,
        "thz_force_t": thz_force_t,
        "thz_force": thz_force,
        "thz_position_t": thz_position_t,
        "thz_position": thz_position,
        "thz_pulse_t": thz_pulse_t,
        "thz_pulse": thz_pulse,
        "thz_time_axis": time_axis,
    }


def _nearest_indices(src_t: np.ndarray, query_t: np.ndarray):
    src_t = src_t.astype(float)
    query_t = query_t.astype(float)

    if len(src_t) == 0 or len(query_t) == 0:
        return np.array([], dtype=np.int64), np.array([], dtype=float)

    idx = np.searchsorted(src_t, query_t, side="left")
    idx0 = np.clip(idx - 1, 0, len(src_t) - 1)
    idx1 = np.clip(idx,     0, len(src_t) - 1)

    d0 = np.abs(query_t - src_t[idx0])
    d1 = np.abs(query_t - src_t[idx1])

    use1 = d1 < d0
    out = idx0
    out[use1] = idx1[use1]
    return out, np.minimum(d0, d1)


def _load_bag_derived(bag_path: str):
    t = []
    z_abs = []
    fz = []

    with rosbag.Bag(bag_path, "r") as bag:
        for topic, msg, stamp in bag.read_messages(topics=["/derived"]):
            if msg is None or not hasattr(msg, "data") or len(msg.data) < 6:
                continue
            t.append(float(msg.data[0]))      # t_ros_sec
            z_abs.append(float(msg.data[3]))  # z_abs
            fz.append(float(msg.data[5]))     # fz

    if len(t) == 0:
        return None

    t = np.array(t, dtype=float)
    order = np.argsort(t)
    return {
        "bag_t": t[order],
        "bag_z_abs": np.array(z_abs, dtype=float)[order],
        "bag_fz": np.array(fz, dtype=float)[order],
        "source": "/derived"
    }


def _load_bag_fallback_raw(bag_path: str,
                           ee_pose_topic="/tool_link_ee_pose",
                           wrench_topic="/cartesian_wrench_tool_ts"):
    pose_t, pose_z = [], []
    wrench_t, wrench_fz = [], []

    with rosbag.Bag(bag_path, "r") as bag:
        for topic, msg, stamp in bag.read_messages(topics=[ee_pose_topic, wrench_topic]):
            if topic == ee_pose_topic:
                ts = msg.header.stamp.to_sec() if msg.header.stamp.to_sec() > 0 else stamp.to_sec()
                pose_t.append(float(ts))
                pose_z.append(float(msg.transform.translation.z))
            elif topic == wrench_topic:
                ts = msg.header.stamp.to_sec() if msg.header.stamp.to_sec() > 0 else stamp.to_sec()
                wrench_t.append(float(ts))
                wrench_fz.append(float(msg.wrench.force.z))

    if len(pose_t) == 0 or len(wrench_t) == 0:
        return None

    pose_t = np.array(pose_t, dtype=float)
    order = np.argsort(pose_t)
    pose_t = pose_t[order]
    pose_z = np.array(pose_z, dtype=float)[order]

    wrench_t = np.array(wrench_t, dtype=float)
    order = np.argsort(wrench_t)
    wrench_t = wrench_t[order]
    wrench_fz = np.array(wrench_fz, dtype=float)[order]

    idx, _ = _nearest_indices(wrench_t, pose_t)
    fz = wrench_fz[idx]

    return {
        "bag_t": pose_t,
        "bag_z_abs": pose_z,
        "bag_fz": fz,
        "source": "raw_fallback"
    }


def merge_to_npz(base_name: str,
                 bag_path: str,
                 out_npz_path: str,
                 max_match_dt: float = 0.10):

    home = os.path.expanduser("~")
    thz = _load_thz_txt(base_name, home)

    if not os.path.exists(bag_path):
        raise FileNotFoundError(bag_path)

    bag_data = _load_bag_derived(bag_path)
    if bag_data is None:
        bag_data = _load_bag_fallback_raw(bag_path)
    if bag_data is None:
        raise RuntimeError("Cannot read /derived or raw topics from bag.")

    # 用 thz_time_ros 作为主时间轴（这是最稳的）
    t_master = thz["thz_time_ros"]
    bag_t = bag_data["bag_t"]

    idx, dt = _nearest_indices(bag_t, t_master)
    valid = (dt <= float(max_match_dt))

    bag_fz_at = np.full((len(t_master),), np.nan, dtype=float)
    bag_z_at  = np.full((len(t_master),), np.nan, dtype=float)

    bag_fz = bag_data.get("bag_fz", None)
    bag_z  = bag_data.get("bag_z_abs", None)

    if bag_fz is not None and len(bag_fz) == len(bag_t):
        bag_fz_at[valid] = np.array(bag_fz, dtype=float)[idx[valid]]
    if bag_z is not None and len(bag_z) == len(bag_t):
        bag_z_at[valid] = np.array(bag_z, dtype=float)[idx[valid]]

    os.makedirs(os.path.dirname(out_npz_path), exist_ok=True)
    np.savez(
        out_npz_path,
        record_name=base_name,

        # THz
        thz_time_ros=thz["thz_time_ros"],
        thz_time_rel=thz["thz_time_rel"],

        thz_force=thz["thz_force"],
        thz_force_t=thz["thz_force_t"],

        thz_position=thz["thz_position"],
        thz_position_t=thz["thz_position_t"],

        thz_pulse=thz["thz_pulse"],
        thz_pulse_t=thz["thz_pulse_t"],
        thz_time_axis=thz["thz_time_axis"],

        # Bag (for traceability)
        bag_source=bag_data.get("source", ""),
        bag_t=bag_t,
        bag_fz=np.array(bag_fz, dtype=float) if bag_fz is not None else np.array([]),
        bag_z_abs=np.array(bag_z, dtype=float) if bag_z is not None else np.array([]),

        # Alignment result (关键：可验证对齐质量)
        match_idx=idx.astype(np.int32),
        match_dt=dt.astype(float),
        match_valid=valid.astype(np.uint8),
        max_match_dt=float(max_match_dt),

        # Signals aligned to thz_time_ros (一一对应)
        bag_fz_at_thz=bag_fz_at,
        bag_z_at_thz=bag_z_at,
    )

    return out_npz_path


def main():
    """
    usage:
      merge_bag_thz_to_npz.py <base_name> <bag_path> [out_npz_path] [max_match_dt]
    """
    if len(sys.argv) < 3:
        print("Usage: merge_bag_thz_to_npz.py <base_name> <bag_path> [out_npz_path] [max_match_dt]")
        sys.exit(2)

    base_name = sys.argv[1]
    bag_path = sys.argv[2]

    home = os.path.expanduser("~")
    out_npz = sys.argv[3] if len(sys.argv) >= 4 else os.path.join(home, "Recordings", "npz", f"{base_name}_merged.npz")
    max_dt = float(sys.argv[4]) if len(sys.argv) >= 5 else 0.10

    out = merge_to_npz(base_name, bag_path, out_npz, max_match_dt=max_dt)
    print("Merged npz saved:", out)


if __name__ == "__main__":
    main()
