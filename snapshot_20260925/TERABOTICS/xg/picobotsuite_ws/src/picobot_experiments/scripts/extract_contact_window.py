#!/usr/bin/env python3
"""Create non-destructive rosbag clips around force-contact time."""

import argparse
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path

import rosbag
import rospy


STATUS_TOPIC = "/experiment/thz_scan_status"
METADATA_TOPIC = "/experiment/trial_metadata"
BIASED_WRENCH_TOPIC = "/cartesian_wrench_tool_biased"
CONTACT_EVENT = "force_contact_settling"
SERVER_EVENT = "server_initializing"
CARRY_FORWARD_TOPICS = (
    "/recording_start",
    "/tf_static",
    METADATA_TOPIC,
)


def _input_bags(inputs):
    paths = []
    for value in inputs:
        path = Path(value).expanduser()
        if path.is_dir():
            paths.extend(sorted(path.glob("*.bag")))
        else:
            paths.append(path)
    unique = []
    seen = set()
    for path in paths:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(resolved)
    if not unique:
        raise RuntimeError("No input bag files found")
    return unique


def _contact_from_events(bag):
    contact_stamp = None
    server_stamp = None
    reference_stamp = None
    server_delay = None
    for topic, message, stamp in bag.read_messages(
        topics=[STATUS_TOPIC, METADATA_TOPIC]
    ):
        if topic == STATUS_TOPIC:
            if message.data == CONTACT_EVENT and contact_stamp is None:
                contact_stamp = stamp.to_sec()
            elif message.data == SERVER_EVENT and server_stamp is None:
                server_stamp = stamp.to_sec()
        else:
            try:
                metadata = json.loads(message.data)
            except (TypeError, ValueError):
                continue
            if metadata.get("phase") == "reference" and reference_stamp is None:
                reference_stamp = stamp.to_sec()
                server_delay = float(
                    metadata.get("thz", {}).get("server_start_delay_s", 6.0)
                )

    if contact_stamp is not None:
        return contact_stamp, "force_contact_settling status"

    # Older bags can miss the first status messages while the recorder is
    # subscribing. The reference metadata and server event are published
    # immediately after the configured post-contact delay, so they provide a
    # deterministic fallback for those bags.
    delay = 6.0 if server_delay is None else server_delay
    if server_stamp is not None:
        return server_stamp - delay, "server_initializing minus {:.3f}s".format(delay)
    if reference_stamp is not None:
        return reference_stamp - delay, "reference metadata minus {:.3f}s".format(delay)
    return None, None


def _first_force_crossing(bag, threshold, start_time, end_time):
    for _, message, stamp in bag.read_messages(
        topics=[BIASED_WRENCH_TOPIC],
        start_time=rospy.Time.from_sec(start_time),
        end_time=rospy.Time.from_sec(end_time),
    ):
        value = float(message.wrench.force.z)
        if abs(value) >= threshold:
            return stamp.to_sec(), value
    return None, None


def find_contact(bag, threshold):
    contact_stamp, method = _contact_from_events(bag)
    bag_start = bag.get_start_time()
    bag_end = bag.get_end_time()

    if contact_stamp is None:
        crossing_stamp, crossing_force = _first_force_crossing(
            bag, threshold, bag_start, bag_end
        )
        if crossing_stamp is None:
            raise RuntimeError(
                "No contact status, timing fallback, or |biased Fz| >= {:.3f} N"
                .format(threshold)
            )
        return crossing_stamp, "first biased-force threshold crossing", crossing_stamp, crossing_force

    crossing_stamp, crossing_force = _first_force_crossing(
        bag,
        threshold,
        max(bag_start, contact_stamp - 1.0),
        min(bag_end, contact_stamp + 1.0),
    )
    return contact_stamp, method, crossing_stamp, crossing_force


def _window_label(value):
    return ("{:.3f}".format(value)).rstrip("0").rstrip(".").replace(".", "p")


def extract_one(source, output_directory, before, after, threshold, compression):
    with rosbag.Bag(str(source), "r") as input_bag:
        bag_start = input_bag.get_start_time()
        bag_end = input_bag.get_end_time()
        contact, method, crossing, crossing_force = find_contact(
            input_bag, threshold
        )
        window_start = max(bag_start, contact - before)
        window_end = min(bag_end, contact + after)

        output_name = "{}_contact_pre{}s_post{}s.bag".format(
            source.stem, _window_label(before), _window_label(after)
        )
        output_path = output_directory / output_name
        if output_path.exists():
            raise RuntimeError("Output already exists: {}".format(output_path))

        output_directory.mkdir(parents=True, exist_ok=True)
        carry_forward = {}
        carry_end = max(bag_start, window_start - 1e-9)
        if carry_end > bag_start:
            for topic, message, stamp, connection_header in input_bag.read_messages(
                topics=list(CARRY_FORWARD_TOPICS),
                end_time=rospy.Time.from_sec(carry_end),
                return_connection_header=True,
            ):
                carry_forward[topic] = (message, stamp, connection_header)

        counts = Counter()
        with rosbag.Bag(str(output_path), "w", compression=compression) as output_bag:
            output_start = rospy.Time.from_sec(window_start)
            for topic in CARRY_FORWARD_TOPICS:
                saved = carry_forward.get(topic)
                if saved is None:
                    continue
                message, _, connection_header = saved
                output_bag.write(
                    topic,
                    message,
                    t=output_start,
                    connection_header=connection_header,
                )
                counts[topic] += 1

            for topic, message, stamp, connection_header in input_bag.read_messages(
                start_time=rospy.Time.from_sec(window_start),
                end_time=rospy.Time.from_sec(window_end),
                return_connection_header=True,
            ):
                output_bag.write(
                    topic,
                    message,
                    t=stamp,
                    connection_header=connection_header,
                )
                counts[topic] += 1

    metadata = {
        "source_bag": str(source),
        "output_bag": str(output_path),
        "contact_detection_method": method,
        "contact_time": contact,
        "contact_local_time": datetime.fromtimestamp(contact).astimezone().isoformat(),
        "contact_offset_from_source_start_s": contact - bag_start,
        "biased_force_threshold_N": threshold,
        "biased_force_crossing_time": crossing,
        "biased_force_crossing_fz_N": crossing_force,
        "requested_before_s": before,
        "requested_after_s": after,
        "actual_before_s": contact - window_start,
        "actual_after_s": window_end - contact,
        "window_start": window_start,
        "window_end": window_end,
        "message_count": int(sum(counts.values())),
        "topic_message_counts": dict(sorted(counts.items())),
        "compression": compression,
    }
    sidecar = output_path.with_suffix(".json")
    sidecar.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")
    print(
        "{}: contact +{:.6f}s via {}; wrote {:.3f}s before / {:.3f}s after "
        "to {} ({:.3f} GiB)".format(
            source.name,
            contact - bag_start,
            method,
            metadata["actual_before_s"],
            metadata["actual_after_s"],
            output_path,
            os.path.getsize(output_path) / (1024.0 ** 3),
        )
    )
    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Extract new bags around each experiment's force contact"
    )
    parser.add_argument("bags", nargs="+", help="Input .bag files or directories")
    parser.add_argument("--before", type=float, default=2.0)
    parser.add_argument("--after", type=float, default=6.0)
    parser.add_argument("--threshold", type=float, default=1.0)
    parser.add_argument("--output-directory", default="")
    parser.add_argument(
        "--compression", choices=("none", "bz2", "lz4"), default="none"
    )
    args = parser.parse_args()
    if args.before < 0 or args.after < 0:
        parser.error("--before and --after must be non-negative")
    if args.threshold <= 0:
        parser.error("--threshold must be positive")

    sources = _input_bags(args.bags)
    default_output = sources[0].parent / "contact_windows"
    output_directory = (
        Path(args.output_directory).expanduser().resolve()
        if args.output_directory
        else default_output
    )
    for source in sources:
        extract_one(
            source,
            output_directory,
            args.before,
            args.after,
            args.threshold,
            args.compression,
        )


if __name__ == "__main__":
    main()
