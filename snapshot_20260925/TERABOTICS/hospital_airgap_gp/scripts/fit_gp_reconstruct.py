#!/usr/bin/env python3
import argparse
from pathlib import Path

from gp_common import (
    load_config,
    load_severity_dataset,
    make_sparse_selection,
    reconstruct_methods,
    save_gp_output,
)


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "configs" / "gp_config.yaml"


def main():
    parser = argparse.ArgumentParser(
        description="Fit a spatial Matérn GP from selected measured lines."
    )
    parser.add_argument("--input", required=True)
    parser.add_argument(
        "--pattern",
        required=True,
        choices=["prefix", "uniform", "progressive"],
    )
    parser.add_argument("--line-count", "--line_count", type=int, required=True)
    parser.add_argument("--target", default="combined_severity")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--points-per-line", type=int)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    config = load_config(args.config)
    points_per_line = (
        args.points_per_line
        if args.points_per_line is not None
        else int(config["selection"]["points_per_line"])
    )
    dataset = load_severity_dataset(args.input, args.target)
    selection = make_sparse_selection(
        dataset, args.pattern, args.line_count, points_per_line
    )
    gp_result = reconstruct_methods(dataset, selection, config)["gp"]
    save_gp_output(
        args.output,
        dataset,
        selection,
        gp_result,
        config["evaluation"],
    )
    print(f"Saved GP reconstruction: {args.output}")
    print(f"Kernel parameters: {gp_result['parameters']}")


if __name__ == "__main__":
    main()
