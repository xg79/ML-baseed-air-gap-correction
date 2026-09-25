#!/usr/bin/env python3
"""Print the contents and common time alignment of one experiment trial."""

import argparse
import os

import numpy as np
import rosbag


def describe_array(name, value):
    array = np.asarray(value)
    text = "  {:30s} shape={} dtype={}".format(name, array.shape, array.dtype)
    if array.size and np.issubdtype(array.dtype, np.number):
        finite = array[np.isfinite(array)]
        if finite.size:
            text += " min={:.9g} max={:.9g}".format(
                float(np.min(finite)), float(np.max(finite))
            )
    print(text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bag", help="Trial .bag file")
    parser.add_argument("thz", nargs="?", help="Matching _thz.npz file")
    args = parser.parse_args()

    bag_path = os.path.expanduser(args.bag)
    thz_path = os.path.expanduser(
        args.thz
        or (bag_path[:-4] + "_thz.npz" if bag_path.endswith(".bag") else bag_path + "_thz.npz")
    )

    print("BAG:", bag_path)
    bag_anchor = None
    with rosbag.Bag(bag_path, "r") as bag:
        info = bag.get_type_and_topic_info()[1]
        for topic in sorted(info):
            entry = info[topic]
            print("  {:65s} {:7d}  {}".format(topic, entry.message_count, entry.msg_type))
        for _, message, _ in bag.read_messages(topics=["/recording_start"]):
            bag_anchor = message.data.to_sec()
            break

    print("\nTHZ:", thz_path)
    with np.load(thz_path, allow_pickle=False) as data:
        for name in sorted(data.files):
            describe_array(name, data[name])

        anchor = (
            float(data["recording_start_ros_time"])
            if "recording_start_ros_time" in data.files
            else bag_anchor
        )
        if anchor is not None:
            print("\nALIGNMENT relative to /recording_start:")
            for name in ("reference_stamp", "point_stamps", "image_pulse_stamps"):
                if name not in data.files:
                    continue
                relative = np.asarray(data[name], dtype=float) - anchor
                if relative.size:
                    print(
                        "  {:30s} count={} start={:.6f}s end={:.6f}s".format(
                            name, relative.size, float(relative.flat[0]),
                            float(relative.flat[-1])
                        )
                    )
        else:
            print("\nALIGNMENT unavailable: /recording_start was not saved")


if __name__ == "__main__":
    main()
