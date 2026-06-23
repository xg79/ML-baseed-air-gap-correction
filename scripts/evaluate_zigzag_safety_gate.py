#!/usr/bin/env python3
"""Evaluate a calibrated air-gap/good-contact safety gate."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import minimize_scalar
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from zigzag_ml_common import CLASS_NAMES, load_feature_cache, make_classical_vectors


def model_factory():
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(
            C=0.1,
            max_iter=5000,
            class_weight="balanced",
            random_state=123,
        ),
    )


def log_probabilities(model, features):
    return np.log(np.clip(model.predict_proba(features), 1e-8, 1.0))


def softmax(values):
    values = values - values.max(axis=1, keepdims=True)
    values = np.exp(values)
    return values / values.sum(axis=1, keepdims=True)


def fit_temperature(scores, labels):
    def objective(log_temperature):
        probabilities = softmax(scores / np.exp(log_temperature))
        return log_loss(labels, probabilities, labels=[0, 1])

    # Do not sharpen probabilities on these very small calibration folds.
    result = minimize_scalar(objective, bounds=(0.0, 3.0), method="bounded")
    return float(np.exp(result.x))


def expected_calibration_error(probabilities, labels, bins=10):
    confidence = np.maximum(probabilities, 1.0 - probabilities)
    predictions = probabilities >= 0.5
    correct = predictions == labels
    edges = np.linspace(0.0, 1.0, bins + 1)
    error = 0.0
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (confidence > low) & (confidence <= high)
        if np.any(mask):
            error += mask.mean() * abs(correct[mask].mean() - confidence[mask].mean())
    return float(error)


def decision_metrics(gap_probabilities, labels, thresholds):
    predictions = gap_probabilities >= thresholds
    true_gap = labels == 1
    true_good = labels == 0
    return {
        "gap_recall": float(np.mean(predictions[true_gap])),
        "good_contact_specificity": float(np.mean(~predictions[true_good])),
        "false_safe_rate": float(np.mean(~predictions[true_gap])),
    }


def evaluate_prefix(features, labels, repetitions):
    probabilities = np.zeros(labels.size, dtype=float)
    safety_thresholds = np.zeros(labels.size, dtype=float)
    temperatures = []
    fold_thresholds = []
    calibration_gap_counts = []

    for test_group in sorted(np.unique(repetitions)):
        outer_train = repetitions != test_group
        outer_test = repetitions == test_group
        outer_indices = np.flatnonzero(outer_train)
        inner_scores = np.zeros((outer_train.sum(), 2), dtype=float)
        inner_labels = labels[outer_train]

        for calibration_group in sorted(np.unique(repetitions[outer_train])):
            inner_train = outer_train & (repetitions != calibration_group)
            inner_test = repetitions == calibration_group
            model = model_factory()
            model.fit(features[inner_train], labels[inner_train])
            local_indices = np.searchsorted(
                outer_indices, np.flatnonzero(inner_test)
            )
            inner_scores[local_indices] = log_probabilities(
                model, features[inner_test]
            )

        temperature = fit_temperature(inner_scores, inner_labels)
        temperatures.append(temperature)
        inner_gap_probabilities = softmax(inner_scores / temperature)[:, 1]

        # With 20 calibration gap samples, the minimum-score rule has a
        # finite-sample false-safe rank bound of 1 / (20 + 1), assuming the
        # future sample is exchangeable with the calibration data.
        calibration_gap = inner_gap_probabilities[inner_labels == 1]
        threshold = float(np.min(calibration_gap))
        fold_thresholds.append(threshold)
        calibration_gap_counts.append(int(calibration_gap.size))

        final_model = model_factory()
        final_model.fit(features[outer_train], labels[outer_train])
        test_scores = log_probabilities(final_model, features[outer_test])
        test_indices = np.flatnonzero(outer_test)
        probabilities[test_indices] = softmax(test_scores / temperature)[:, 1]
        safety_thresholds[test_indices] = threshold

    metrics = {
        "roc_auc": float(roc_auc_score(labels, probabilities)),
        "nll": float(
            log_loss(
                labels,
                np.column_stack([1.0 - probabilities, probabilities]),
                labels=[0, 1],
            )
        ),
        "brier": float(np.mean(np.square(probabilities - labels))),
        "ece": expected_calibration_error(probabilities, labels),
        "temperatures": temperatures,
        "safety_thresholds": fold_thresholds,
        "calibration_gap_counts": calibration_gap_counts,
        "fixed_0_5": decision_metrics(probabilities, labels, 0.5),
        "calibration_min_policy": decision_metrics(
            probabilities, labels, safety_thresholds
        ),
    }
    return metrics, probabilities, safety_thresholds


def plot_results(output_dir, results):
    prefixes = np.arange(1, 9)
    auc = [entry["metrics"]["roc_auc"] for entry in results]
    recall = [
        entry["metrics"]["calibration_min_policy"]["gap_recall"]
        for entry in results
    ]
    specificity = [
        entry["metrics"]["calibration_min_policy"]["good_contact_specificity"]
        for entry in results
    ]

    figure, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    axes[0].plot(prefixes, auc, "-o", color="tab:blue")
    axes[0].set_title("Binary air-gap gate")
    axes[0].set_ylabel("Leave-repetition-out ROC AUC")
    axes[1].plot(prefixes, recall, "-o", label="air-gap recall")
    axes[1].plot(prefixes, specificity, "-o", label="good-contact specificity")
    axes[1].set_title("Calibration-only safety threshold")
    axes[1].set_ylabel("Rate")
    axes[1].legend()
    for axis in axes:
        axis.set_xlabel("Completed zigzag lines")
        axis.set_xticks(prefixes)
        axis.set_ylim(0.0, 1.05)
        axis.grid(alpha=0.3)
    figure.tight_layout()
    figure.savefig(Path(output_dir) / "safety_gate_metrics.png", dpi=170)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--feature-cache", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    data = load_feature_cache(args.feature_cache)
    good_index = int(np.flatnonzero(data["class_names"] == "good_contact")[0])
    labels = (data["labels"] != good_index).astype(np.int64)

    results = []
    all_probabilities = []
    all_thresholds = []
    for prefix in range(1, 9):
        features = make_classical_vectors(data["feature_maps"], prefix)
        metrics, probabilities, thresholds = evaluate_prefix(
            features, labels, data["repetitions"]
        )
        results.append({"prefix_lines": prefix, "metrics": metrics})
        all_probabilities.append(probabilities)
        all_thresholds.append(thresholds)
        policy = metrics["calibration_min_policy"]
        print(
            "Safety gate prefix {}: AUC={:.3f}, gap recall={:.3f}, "
            "good specificity={:.3f}".format(
                prefix,
                metrics["roc_auc"],
                policy["gap_recall"],
                policy["good_contact_specificity"],
            )
        )

    with (args.output_dir / "safety_gate_metrics.json").open("w") as output:
        json.dump(results, output, indent=2)
    np.savez_compressed(
        args.output_dir / "safety_gate_oof_predictions.npz",
        gap_probabilities=np.stack(all_probabilities),
        safety_thresholds=np.stack(all_thresholds),
        binary_labels=labels,
        multiclass_labels=data["labels"],
        repetitions=data["repetitions"],
        class_names=CLASS_NAMES,
        sample_names=data["sample_names"],
    )
    plot_results(args.output_dir, results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
