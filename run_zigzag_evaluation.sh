#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# -lt 1 ]]; then
  echo "Usage: $0 RAW_SESSION_DIR [OUTPUT_DIR]" >&2
  exit 2
fi

DATA_DIR="$1"
OUTPUT_DIR="${2:-$SCRIPT_DIR/analysis/zigzag_airgap}"
PYTHON="${PYTHON:-python3}"

mkdir -p "$OUTPUT_DIR"
MPLCONFIGDIR=/tmp/matplotlib \
  "$PYTHON" \
  "$SCRIPT_DIR/scripts/evaluate_zigzag_classical.py" \
  --data-dir "$DATA_DIR" \
  --output-dir "$OUTPUT_DIR"

MPLCONFIGDIR=/tmp/matplotlib \
  "$PYTHON" \
  "$SCRIPT_DIR/scripts/evaluate_zigzag_safety_gate.py" \
  --feature-cache "$OUTPUT_DIR/feature_maps.npz" \
  --output-dir "$OUTPUT_DIR"

"$PYTHON" "$SCRIPT_DIR/scripts/evaluate_zigzag_lstm.py" \
  --feature-cache "$OUTPUT_DIR/feature_maps.npz" \
  --output-dir "$OUTPUT_DIR"

MPLCONFIGDIR=/tmp/matplotlib \
  "$PYTHON" \
  "$SCRIPT_DIR/scripts/summarize_zigzag_evaluation.py" \
  --output-dir "$OUTPUT_DIR"
