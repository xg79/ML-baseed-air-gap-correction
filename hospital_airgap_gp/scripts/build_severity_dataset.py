#!/usr/bin/env python3
import argparse
import json
from pathlib import Path

from gp_common import build_severity_dataset


def main():
    parser = argparse.ArgumentParser(
        description="Convert hospital THz waveforms into point-level severity."
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--scan-id")
    parser.add_argument("--processed-feature")
    parser.add_argument(
        "--metadata-json",
        help="Optional JSON object to preserve scan metadata.",
    )
    args = parser.parse_args()

    metadata = json.loads(args.metadata_json) if args.metadata_json else {}
    scan_id = args.scan_id or Path(args.input).stem
    output = build_severity_dataset(
        args.input,
        args.output,
        scan_id,
        cached_feature_path=args.processed_feature,
        metadata=metadata,
    )
    print(f"Saved severity dataset: {output}")


if __name__ == "__main__":
    main()
