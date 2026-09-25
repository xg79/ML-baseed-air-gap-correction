#!/usr/bin/env python3
import argparse
from pathlib import Path

from gp_common import (
    load_severity_dataset,
    make_sparse_selection,
    save_sparse_selection,
)


def main():
    parser = argparse.ArgumentParser(
        description="Create sparse measured-line subsets from a full scan."
    )
    parser.add_argument("--input", required=True)
    parser.add_argument(
        "--patterns",
        nargs="+",
        default=["prefix", "uniform"],
        choices=["prefix", "uniform", "progressive"],
    )
    parser.add_argument(
        "--line-counts",
        "--line_counts",
        nargs="+",
        type=int,
        default=[2, 4, 6, 8, 12],
    )
    parser.add_argument("--points-per-line", type=int, default=24)
    parser.add_argument("--target", default="combined_severity")
    parser.add_argument("--output-dir", "--output_dir", required=True)
    args = parser.parse_args()

    dataset = load_severity_dataset(args.input, args.target)
    output_dir = Path(args.output_dir)
    full_line_count = len(dataset["line_summary"])
    print(
        f"{dataset['scan_id']}: detected {full_line_count} measured zigzag lines"
    )
    for pattern in args.patterns:
        for line_count in args.line_counts:
            if line_count >= full_line_count:
                print(
                    f"Skip {pattern}/{line_count}: no held-out line would remain"
                )
                continue
            selection = make_sparse_selection(
                dataset, pattern, line_count, args.points_per_line
            )
            output = (
                output_dir
                / f"{dataset['scan_id']}__{pattern}{line_count}_selection.npz"
            )
            save_sparse_selection(output, selection, dataset["scan_id"])
            selected = ",".join(
                str(int(value)) for value in selection["selected_line_ids"]
            )
            print(f"Saved {output} (line IDs: {selected})")


if __name__ == "__main__":
    main()
