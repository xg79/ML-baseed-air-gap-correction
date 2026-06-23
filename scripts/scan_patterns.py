#!/usr/bin/env python3
"""Continuous waypoint generators for progressive THz scans."""

import argparse
from pathlib import Path

import numpy as np


def _validate_radius(radius):
    radius = float(radius)
    if not np.isfinite(radius) or radius <= 0:
        raise ValueError("R must be a positive finite number")
    return radius


def generate_perimeter_pattern(R):
    """Return a closed square perimeter starting at the lower-left corner."""
    R = _validate_radius(R)
    return np.asarray(
        [
            [-R, -R],
            [-R, R],
            [R, R],
            [R, -R],
            [-R, -R],
        ],
        dtype=float,
    )


def generate_single_edge_pattern(R):
    """Return the first edge of the progressive perimeter scan."""
    return generate_perimeter_pattern(R)[:2].copy()


def generate_two_edge_pattern(R):
    """Return two connected edges of the progressive perimeter scan."""
    return generate_perimeter_pattern(R)[:3].copy()


def generate_three_edge_pattern(R):
    """Return three connected edges of the progressive perimeter scan."""
    return generate_perimeter_pattern(R)[:4].copy()


def generate_zigzag_pattern(R, num_lines):
    """Return endpoints for a continuous horizontal serpentine scan.

    For eight lines this returns 16 waypoints. The stage scans left-to-right
    on one line, moves vertically at the side, then scans right-to-left on the
    next line. This avoids slow jumps across the scan area.
    """
    R = _validate_radius(R)
    if isinstance(num_lines, bool) or int(num_lines) != num_lines:
        raise ValueError("num_lines must be an integer")
    num_lines = int(num_lines)
    if num_lines < 2:
        raise ValueError("num_lines must be at least 2")

    y_positions = np.linspace(-R, R, num_lines)
    waypoints = []
    for line_index, y in enumerate(y_positions):
        if line_index % 2 == 0:
            waypoints.extend(([-R, y], [R, y]))
        else:
            waypoints.extend(([R, y], [-R, y]))
    return np.asarray(waypoints, dtype=float)


def _build_parser():
    parser = argparse.ArgumentParser(
        description="Generate continuous waypoints for a THz scan pattern."
    )
    parser.add_argument(
        "--pattern",
        choices=("perimeter", "zigzag", "single-edge", "two-edge", "three-edge"),
        default="zigzag",
    )
    parser.add_argument("--radius", type=float, default=7.0)
    parser.add_argument("--num-lines", type=int, default=8)
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional .npy file for the generated waypoint array.",
    )
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    generators = {
        "perimeter": lambda: generate_perimeter_pattern(args.radius),
        "zigzag": lambda: generate_zigzag_pattern(args.radius, args.num_lines),
        "single-edge": lambda: generate_single_edge_pattern(args.radius),
        "two-edge": lambda: generate_two_edge_pattern(args.radius),
        "three-edge": lambda: generate_three_edge_pattern(args.radius),
    }
    waypoints = generators[args.pattern]()

    print("Pattern: {}".format(args.pattern))
    print("Waypoints: {}".format(waypoints.shape[0]))
    print(waypoints)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        np.save(str(args.output), waypoints)
        print("Saved: {}".format(args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
