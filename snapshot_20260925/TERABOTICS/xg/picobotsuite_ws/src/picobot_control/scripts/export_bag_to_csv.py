#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import math
import csv
import rosbag


def resolve_bag_path(file_base):
    home = os.path.expanduser("~")
    if os.path.isabs(file_base) and file_base.endswith(".bag"):
        return file_base
    name = file_base if file_base.endswith(".bag") else (file_base + ".bag")
    return os.path.join(home, "Recordings", "bags", name)


def resolve_csv_path(bag_path):
    base, _ = os.path.splitext(bag_path)
    return base + ".csv"


def is_nan(x):
    return isinstance(x, float) and math.isnan(x)


def export_bag_to_csv(bag_path, csv_path):
    metadata_text = None
    contact_text = None
    speed_1s = None
    speed_1s_info = None

    rows = []

    with rosbag.Bag(bag_path) as bag:
        # 读说明/事件
        for topic, msg, t in bag.read_messages(topics=[
            "/recording_metadata",
            "/contact_event",
            "/pre_contact_speed_1s",
            "/pre_contact_speed_1s_info"
        ]):
            if topic == "/recording_metadata":
                metadata_text = msg.data
            elif topic == "/contact_event":
                contact_text = msg.data
            elif topic == "/pre_contact_speed_1s":
                speed_1s = float(msg.data)
            elif topic == "/pre_contact_speed_1s_info":
                speed_1s_info = msg.data

        # 读主数据
        for topic, msg, t in bag.read_messages(topics=["/derived"]):
            data = list(msg.data)
            if len(data) < 5:
                continue

            t_rel = data[0]
            t_contact_rel = data[1]
            z_abs = data[2]
            dz = data[3]
            fz = data[4]

            row = {
                "t_rel_s": t_rel,
                "t_contact_rel_s": "" if is_nan(t_contact_rel) else t_contact_rel,
                "z_abs_m": z_abs,
                "z_abs_mm": z_abs * 1000.0,
                "dz_m": "" if is_nan(dz) else dz,
                "dz_mm": "" if is_nan(dz) else dz * 1000.0,
                "fz_N": fz
            }
            rows.append(row)

    # 写 CSV（带注释头）
    fieldnames = ["t_rel_s", "t_contact_rel_s", "z_abs_m", "z_abs_mm", "dz_m", "dz_mm", "fz_N"]

    with open(csv_path, "w", newline="") as f:
        # 注释头，方便回溯
        f.write("# Exported from ROS bag: {}\n".format(bag_path))
        if speed_1s is not None:
            f.write("# pre_contact_speed_last_1s_m_per_s: {:.6f}\n".format(speed_1s))
        if speed_1s_info:
            for line in speed_1s_info.splitlines():
                f.write("# {}\n".format(line))
        if contact_text:
            for line in contact_text.splitlines():
                f.write("# {}\n".format(line))
        if metadata_text:
            for line in metadata_text.splitlines():
                f.write("# {}\n".format(line))

        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)

    print("CSV exported to:", csv_path)
    print("Rows:", len(rows))


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 export_bag_to_csv.py <bag_name_without_ext OR full_path_to_bag>")
        print("Example: python3 export_bag_to_csv.py asd")
        sys.exit(1)

    file_base = sys.argv[1].strip()
    bag_path = resolve_bag_path(file_base)

    if not os.path.exists(bag_path):
        print("Bag not found:", bag_path)
        sys.exit(1)

    csv_path = resolve_csv_path(bag_path)
    export_bag_to_csv(bag_path, csv_path)


if __name__ == "__main__":
    main()
