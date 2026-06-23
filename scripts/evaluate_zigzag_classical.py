#!/usr/bin/env python3
"""Evaluate regularized classical models and calibrated confidence."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import minimize_scalar
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    log_loss,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from zigzag_ml_common import (
    CLASS_NAMES,
    build_feature_cache,
    load_feature_cache,
    make_classical_vectors,
    softmax,
)


def model_factory(name):
    if name == "logistic":
        return make_pipeline(
            StandardScaler(),
            LogisticRegression(C=0.1, max_iter=5000, class_weight="balanced"),
        )
    if name == "extra_trees":
        return ExtraTreesClassifier(
            n_estimators=500,
            max_features=0.5,
            class_weight="balanced",
            random_state=123,
        )
    raise ValueError(name)


def model_scores(model, features):
    if hasattr(model, "decision_function"):
        return model.decision_function(features)
    probabilities = np.clip(model.predict_proba(features), 1e-8, 1.0)
    return np.log(probabilities)


def fit_temperature(scores, labels):
    def objective(log_temperature):
        probabilities = softmax(scores / np.exp(log_temperature))
        return log_loss(labels, probabilities, labels=np.arange(len(CLASS_NAMES)))

    # Small calibration folds can appear perfectly separable and drive T
    # towards zero, creating unjustified near-1.0 confidence. For this pilot
    # evaluation, calibration may soften probabilities but never sharpen them.
    result = minimize_scalar(objective, bounds=(0.0, 3.0), method="bounded")
    return float(np.exp(result.x))


def expected_calibration_error(probabilities, labels, bins=10):
    confidence = probabilities.max(axis=1)
    correct = probabilities.argmax(axis=1) == labels
    edges = np.linspace(0.0, 1.0, bins + 1)
    error = 0.0
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (confidence > low) & (confidence <= high)
        if np.any(mask):
            error += mask.mean() * abs(correct[mask].mean() - confidence[mask].mean())
    return float(error)


def brier_score(probabilities, labels):
    target = np.eye(probabilities.shape[1])[labels]
    return float(np.mean(np.sum(np.square(probabilities - target), axis=1)))


def safety_metrics(predictions, labels):
    good_index = int(np.flatnonzero(CLASS_NAMES == "good_contact")[0])
    true_gap = labels != good_index
    predicted_gap = predictions != good_index
    return {
        "airgap_recall": float(np.mean(predicted_gap[true_gap])),
        "good_contact_specificity": float(np.mean(~predicted_gap[~true_gap])),
        "false_safe_rate": float(np.mean(~predicted_gap[true_gap])),
    }


def conformal_threshold(probabilities, labels, alpha):
    scores = 1.0 - probabilities[np.arange(labels.size), labels]
    level = min(1.0, np.ceil((labels.size + 1) * (1.0 - alpha)) / labels.size)
    return float(np.quantile(scores, level, method="higher"))


def evaluate_model(name, features, labels, repetitions):
    all_probabilities = np.zeros((labels.size, len(CLASS_NAMES)), dtype=float)
    conformal_sizes = {0.1: np.zeros(labels.size), 0.2: np.zeros(labels.size)}
    conformal_covered = {0.1: np.zeros(labels.size, dtype=bool), 0.2: np.zeros(labels.size, dtype=bool)}
    temperatures = []

    for test_group in sorted(np.unique(repetitions)):
        outer_train = repetitions != test_group
        outer_test = repetitions == test_group
        inner_scores = np.zeros((outer_train.sum(), len(CLASS_NAMES)))
        inner_labels = labels[outer_train]
        outer_indices = np.flatnonzero(outer_train)

        for calibration_group in sorted(np.unique(repetitions[outer_train])):
            inner_train = outer_train & (repetitions != calibration_group)
            inner_test = repetitions == calibration_group
            model = model_factory(name)
            model.fit(features[inner_train], labels[inner_train])
            local = np.searchsorted(outer_indices, np.flatnonzero(inner_test))
            inner_scores[local] = model_scores(model, features[inner_test])

        temperature = fit_temperature(inner_scores, inner_labels)
        temperatures.append(temperature)
        inner_probabilities = softmax(inner_scores / temperature)

        final_model = model_factory(name)
        final_model.fit(features[outer_train], labels[outer_train])
        test_scores = model_scores(final_model, features[outer_test])
        test_probabilities = softmax(test_scores / temperature)
        test_indices = np.flatnonzero(outer_test)
        all_probabilities[test_indices] = test_probabilities

        for alpha in conformal_sizes:
            threshold = conformal_threshold(inner_probabilities, inner_labels, alpha)
            sets = test_probabilities >= (1.0 - threshold)
            empty = sets.sum(axis=1) == 0
            sets[empty, test_probabilities[empty].argmax(axis=1)] = True
            conformal_sizes[alpha][test_indices] = sets.sum(axis=1)
            conformal_covered[alpha][test_indices] = sets[
                np.arange(test_indices.size), labels[test_indices]
            ]

    predictions = all_probabilities.argmax(axis=1)
    metrics = {
        "accuracy": float(accuracy_score(labels, predictions)),
        "balanced_accuracy": float(balanced_accuracy_score(labels, predictions)),
        "macro_f1": float(f1_score(labels, predictions, average="macro")),
        "nll": float(log_loss(labels, all_probabilities, labels=np.arange(len(CLASS_NAMES)))),
        "brier": brier_score(all_probabilities, labels),
        "ece": expected_calibration_error(all_probabilities, labels),
        "mean_confidence": float(all_probabilities.max(axis=1).mean()),
        "temperatures": temperatures,
        "confusion_matrix": confusion_matrix(labels, predictions).tolist(),
        **safety_metrics(predictions, labels),
    }
    for alpha in conformal_sizes:
        key = str(int((1.0 - alpha) * 100))
        metrics["conformal_{}_coverage".format(key)] = float(
            conformal_covered[alpha].mean()
        )
        metrics["conformal_{}_mean_set_size".format(key)] = float(
            conformal_sizes[alpha].mean()
        )
    return metrics, all_probabilities


def plot_results(output_dir, results, labels):
    output_dir = Path(output_dir)
    prefixes = np.arange(1, 9)
    figure, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    for model_name, model_results in results.items():
        accuracy = [entry["metrics"]["accuracy"] for entry in model_results]
        confidence = [entry["metrics"]["mean_confidence"] for entry in model_results]
        axes[0].plot(prefixes, accuracy, "-o", label=model_name)
        axes[1].plot(prefixes, confidence, "-o", label=model_name)
    axes[0].set_title("Progressive classification accuracy")
    axes[0].set_xlabel("Completed zigzag lines")
    axes[0].set_ylabel("Leave-repetition-out accuracy")
    axes[0].set_ylim(0.0, 1.05)
    axes[1].set_title("Calibrated confidence")
    axes[1].set_xlabel("Completed zigzag lines")
    axes[1].set_ylabel("Mean maximum probability")
    axes[1].set_ylim(0.0, 1.05)
    for axis in axes:
        axis.grid(alpha=0.3)
        axis.legend()
    figure.tight_layout()
    figure.savefig(output_dir / "classical_progressive_metrics.png", dpi=170)
    plt.close(figure)

    best = results["logistic"][-1]
    matrix = np.asarray(best["metrics"]["confusion_matrix"])
    figure, axis = plt.subplots(figsize=(6, 5))
    image = axis.imshow(matrix, cmap="Blues")
    for row in range(matrix.shape[0]):
        for column in range(matrix.shape[1]):
            axis.text(column, row, matrix[row, column], ha="center", va="center")
    axis.set_xticks(np.arange(len(CLASS_NAMES)), CLASS_NAMES, rotation=45, ha="right")
    axis.set_yticks(np.arange(len(CLASS_NAMES)), CLASS_NAMES)
    axis.set_xlabel("Predicted")
    axis.set_ylabel("True")
    axis.set_title("8-line calibrated logistic confusion matrix")
    figure.colorbar(image, ax=axis)
    figure.tight_layout()
    figure.savefig(output_dir / "classical_confusion_matrix.png", dpi=170)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    cache_path = args.output_dir / "feature_maps.npz"
    build_feature_cache(args.data_dir, cache_path)
    data = load_feature_cache(cache_path)

    results = {}
    saved = {}
    for model_name in ("logistic", "extra_trees"):
        results[model_name] = []
        model_probabilities = []
        for prefix in range(1, 9):
            features = make_classical_vectors(data["feature_maps"], prefix)
            metrics, probabilities = evaluate_model(
                model_name, features, data["labels"], data["repetitions"]
            )
            results[model_name].append({"prefix_lines": prefix, "metrics": metrics})
            model_probabilities.append(probabilities)
            print(
                "{} prefix {}: accuracy={:.3f}, ECE={:.3f}, false-safe={:.3f}".format(
                    model_name,
                    prefix,
                    metrics["accuracy"],
                    metrics["ece"],
                    metrics["false_safe_rate"],
                )
            )
        saved[model_name + "_probabilities"] = np.stack(model_probabilities)

    with (args.output_dir / "classical_metrics.json").open("w") as output:
        json.dump(results, output, indent=2)
    np.savez_compressed(
        args.output_dir / "classical_oof_predictions.npz",
        labels=data["labels"],
        repetitions=data["repetitions"],
        class_names=CLASS_NAMES,
        sample_names=data["sample_names"],
        **saved
    )
    plot_results(args.output_dir, results, data["labels"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
