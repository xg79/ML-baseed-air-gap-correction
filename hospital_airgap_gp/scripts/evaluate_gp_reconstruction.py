#!/usr/bin/env python3
import argparse
from pathlib import Path

from gp_common import (
    aggregate_rows,
    evaluate_reconstruction,
    load_config,
    load_severity_dataset,
    make_sparse_selection,
    reconstruct_methods,
    write_csv,
)


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "configs" / "gp_config.yaml"


def main():
    parser = argparse.ArgumentParser(
        description="Compare GP reconstruction with spatial interpolation baselines."
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--target", default="combined_severity")
    parser.add_argument(
        "--patterns",
        nargs="+",
        choices=["prefix", "uniform", "progressive"],
    )
    parser.add_argument(
        "--line-counts", "--line_counts", nargs="+", type=int
    )
    parser.add_argument("--points-per-line", type=int)
    parser.add_argument("--output", required=True)
    parser.add_argument("--summary-output")
    args = parser.parse_args()

    config = load_config(args.config)
    patterns = args.patterns or config["patterns"]["names"]
    line_counts = args.line_counts or config["patterns"]["line_counts"]
    points_per_line = (
        args.points_per_line
        if args.points_per_line is not None
        else int(config["selection"]["points_per_line"])
    )
    dataset = load_severity_dataset(args.input, args.target)
    rows = []
    for pattern in patterns:
        for line_count in line_counts:
            if line_count >= len(dataset["line_summary"]):
                continue
            selection = make_sparse_selection(
                dataset, pattern, int(line_count), points_per_line
            )
            for method, reconstruction in reconstruct_methods(
                dataset, selection, config
            ).items():
                rows.append(
                    evaluate_reconstruction(
                        dataset,
                        selection,
                        method,
                        reconstruction,
                        config["evaluation"],
                    )
                )
    write_csv(args.output, rows)
    summary_output = args.summary_output or str(
        Path(args.output).with_name(Path(args.output).stem + "_summary.csv")
    )
    write_csv(summary_output, aggregate_rows(rows))
    print(f"Saved {len(rows)} per-configuration rows: {args.output}")
    print(f"Saved aggregate table: {summary_output}")


if __name__ == "__main__":
    main()
