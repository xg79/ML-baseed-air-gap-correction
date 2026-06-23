#!/usr/bin/env python3
"""Create a concise, reproducible report from the zigzag evaluations."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import accuracy_score


def load_json(path):
    with Path(path).open() as source:
        return json.load(source)


def index_only_accuracy(scan_indices, labels, repetitions):
    predictions = np.zeros_like(labels)
    for test_group in sorted(np.unique(repetitions)):
        train = repetitions != test_group
        test = repetitions == test_group
        model = ExtraTreesClassifier(
            n_estimators=500,
            max_features=1.0,
            random_state=123,
        )
        model.fit(scan_indices[train, None], labels[train])
        predictions[test] = model.predict(scan_indices[test, None])
    return float(accuracy_score(labels, predictions))


def create_comparison_plot(output_dir, classical, lstm):
    prefixes = np.arange(1, 9)
    logistic = [
        item["metrics"]["accuracy"] for item in classical["logistic"]
    ]
    extra_trees = [
        item["metrics"]["accuracy"] for item in classical["extra_trees"]
    ]
    recurrent = [item["accuracy"] for item in lstm["metrics"]]
    figure, axis = plt.subplots(figsize=(7.5, 4.8))
    axis.plot(prefixes, logistic, "-o", label="calibrated logistic")
    axis.plot(prefixes, extra_trees, "-o", label="Extra Trees")
    axis.plot(prefixes, recurrent, "-o", label="CNN + LSTM")
    axis.set_xlabel("Completed zigzag lines")
    axis.set_ylabel("Leave-repetition-out accuracy")
    axis.set_xticks(prefixes)
    axis.set_ylim(0.0, 1.05)
    axis.grid(alpha=0.3)
    axis.legend()
    figure.tight_layout()
    figure.savefig(Path(output_dir) / "model_comparison.png", dpi=170)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()

    classical = load_json(args.output_dir / "classical_metrics.json")
    lstm = load_json(args.output_dir / "lstm_metrics.json")
    safety = load_json(args.output_dir / "safety_gate_metrics.json")
    with np.load(args.output_dir / "feature_maps.npz", allow_pickle=False) as data:
        labels = np.asarray(data["labels"])
        repetitions = np.asarray(data["repetitions"])
        scan_indices = np.asarray(data["scan_indices"])
        reference_count = int(np.unique(data["reference_hashes"]).size)
        raw_counts = np.asarray(data["raw_samples_per_line"])
        max_spacing = np.asarray(data["max_raw_spacing_mm"])
        captured_at = np.asarray(data["captured_at"])

    index_accuracy = index_only_accuracy(scan_indices, labels, repetitions)
    create_comparison_plot(args.output_dir, classical, lstm)

    rows = []
    for prefix in range(8):
        logistic = classical["logistic"][prefix]["metrics"]
        trees = classical["extra_trees"][prefix]["metrics"]
        recurrent = lstm["metrics"][prefix]
        gate = safety[prefix]["metrics"]
        gate_policy = gate["calibration_min_policy"]
        rows.append(
            "| {} | {:.1f}% | {:.1f}% | {:.1f}% | {:.3f} | {:.1f}% | {:.1f}% |".format(
                prefix + 1,
                100.0 * logistic["accuracy"],
                100.0 * trees["accuracy"],
                100.0 * recurrent["accuracy"],
                gate["roc_auc"],
                100.0 * gate_policy["gap_recall"],
                100.0 * gate_policy["good_contact_specificity"],
            )
        )

    line7 = classical["logistic"][6]["metrics"]
    line8 = classical["logistic"][7]["metrics"]
    lstm8 = lstm["metrics"][7]
    gate8 = safety[7]["metrics"]["calibration_min_policy"]
    report = """# Eight-line zigzag THz air-gap evaluation

## Data audit

- 30 skin scans: six labels with five repetitions each.
- Every model input is an equal `8 x 80` grid; the original continuous paths contain {raw_min}-{raw_max} pulses per line.
- Maximum observed raw position spacing: {spacing:.3f} mm.
- Reference waveforms used by the 30 scans: {reference_count}.
- Capture interval: `{capture_start}` to `{capture_end}`.
- Labels were acquired in six chronological blocks. A model using only the scan index reaches **{index_accuracy:.1f}%** leave-repetition-out accuracy. This is a strong session/order confound, so the 100% result below is not evidence of cross-day or cross-person generalization.

## Evaluation protocol

All numbers use leave-repetition-number-out evaluation: fold 1 tests all `*1` scans, fold 2 tests all `*2` scans, and so on. Temperature calibration and safety thresholds are fitted only from the outer training data.

| Lines | Logistic | Extra Trees | CNN+LSTM | Gap AUC | Gap recall | Good specificity |
|---:|---:|---:|---:|---:|---:|---:|
{rows}

At seven lines, calibrated logistic regression reaches **{line7_accuracy:.1f}%** with a **{line7_false_safe:.1f}%** false-safe rate. At eight lines it reaches **{line8_accuracy:.1f}%** on these 30 scans. The CNN+LSTM reaches **{lstm8_accuracy:.1f}%** at eight lines and remains overconfident (`ECE={lstm8_ece:.3f}`), so it should not be the sole decision model yet.

The binary safety gate at eight lines has air-gap recall **{gate_recall:.1f}%** and good-contact specificity **{gate_specificity:.1f}%** under its calibration-only threshold. Its finite-sample interpretation still assumes future scans are exchangeable with this one session.

## Recommended model

Use a hierarchical decision:

1. A calibrated binary logistic model decides `air gap` versus `good contact`.
2. If a gap is present, the calibrated six-class logistic model supplies direction (`left/right/top/bottom/global`) and a conformal prediction set.
3. Keep CNN+LSTM as an auxiliary temporal model. Do not let it override the safety gate until substantially more independent sessions are available.
4. For automatic correction, require all eight lines for now. Seven-line output can be shown as provisional, but the observed `left2` sample was falsely declared good contact after seven lines.

## Confidence output

Return three fields rather than one raw softmax number:

- `gap_probability` from the binary gate.
- `direction_probability` from the direction classifier.
- `prediction_set` from conformal calibration; multiple labels mean `uncertain`.

A `good contact` command should only be issued when the safety gate passes. Any disagreement, multi-label conformal set, or out-of-distribution input should produce `uncertain` and finish the full scan.

## Required next dataset

The next collection must randomize label order and include separate sessions, fresh references, different arm/palm positions, and ideally different days or people. Split evaluation by entire session/person, not by scan. Until that dataset exists, these results are a within-session pilot rather than a deployable accuracy estimate.
""".format(
        raw_min=int(raw_counts.min()),
        raw_max=int(raw_counts.max()),
        spacing=float(max_spacing.max()),
        reference_count=reference_count,
        capture_start=str(min(captured_at.tolist())),
        capture_end=str(max(captured_at.tolist())),
        index_accuracy=100.0 * index_accuracy,
        rows="\n".join(rows),
        line7_accuracy=100.0 * line7["accuracy"],
        line7_false_safe=100.0 * line7["false_safe_rate"],
        line8_accuracy=100.0 * line8["accuracy"],
        lstm8_accuracy=100.0 * lstm8["accuracy"],
        lstm8_ece=lstm8["ece"],
        gate_recall=100.0 * gate8["gap_recall"],
        gate_specificity=100.0 * gate8["good_contact_specificity"],
    )
    (args.output_dir / "REPORT.md").write_text(report)
    print("Wrote {}".format(args.output_dir / "REPORT.md"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
