#!/usr/bin/env python3
"""Convert contact-window bags to force-only Vector3Stamped bags."""

import argparse
from pathlib import Path

import rosbag
from geometry_msgs.msg import Vector3Stamped


DEFAULT_INPUT_TOPICS = {
    "/cartesian_wrench_tool": "/force_xyz/original",
    "/cartesian_wrench_tool_biased": "/force_xyz/biased",
}


def input_bags(values):
    paths = []
    for value in values:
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


def force_vector(message):
    output = Vector3Stamped()
    output.header = message.header
    output.vector.x = message.wrench.force.x
    output.vector.y = message.wrench.force.y
    output.vector.z = message.wrench.force.z
    return output


def convert_one(source, output_directory):
    output_directory.mkdir(parents=True, exist_ok=True)
    output = output_directory / (source.stem + "_force_xyz.bag")
    if output.exists():
        raise RuntimeError("Output already exists: {}".format(output))

    counts = {output_topic: 0 for output_topic in DEFAULT_INPUT_TOPICS.values()}
    with rosbag.Bag(str(source), "r") as input_bag:
        available = input_bag.get_type_and_topic_info()[1]
        missing = [topic for topic in DEFAULT_INPUT_TOPICS if topic not in available]
        if missing:
            raise RuntimeError(
                "{} is missing required topics: {}".format(
                    source, ", ".join(missing)
                )
            )
        with rosbag.Bag(str(output), "w") as output_bag:
            for topic, message, stamp in input_bag.read_messages(
                topics=list(DEFAULT_INPUT_TOPICS)
            ):
                output_topic = DEFAULT_INPUT_TOPICS[topic]
                output_bag.write(output_topic, force_vector(message), t=stamp)
                counts[output_topic] += 1

    print(
        "{} -> {} (original={}, biased={})".format(
            source.name,
            output,
            counts["/force_xyz/original"],
            counts["/force_xyz/biased"],
        )
    )
    return output


def main():
    parser = argparse.ArgumentParser(
        description="Keep only original and biased Fx/Fy/Fz from ROS bags"
    )
    parser.add_argument("bags", nargs="+", help="Input .bag files or directories")
    parser.add_argument("--output-directory", default="")
    args = parser.parse_args()

    sources = input_bags(args.bags)
    output_directory = (
        Path(args.output_directory).expanduser().resolve()
        if args.output_directory
        else sources[0].parent / "force_xyz_only"
    )
    for source in sources:
        convert_one(source, output_directory)


if __name__ == "__main__":
    main()
