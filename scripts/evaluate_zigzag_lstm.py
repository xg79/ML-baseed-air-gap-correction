#!/usr/bin/env python3
"""Evaluate a small CNN+LSTM ensemble on progressive zigzag prefixes."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn


class ProgressiveCNNLSTM(nn.Module):
    def __init__(self, input_channels, num_classes):
        super().__init__()
        self.line_encoder = nn.Sequential(
            nn.Conv1d(input_channels, 12, kernel_size=5, padding=2),
            nn.ReLU(),
            nn.Conv1d(12, 12, kernel_size=5, padding=2),
            nn.ReLU(),
            nn.AdaptiveAvgPool1d(10),
            nn.Flatten(),
            nn.Linear(120, 32),
            nn.ReLU(),
            nn.Dropout(0.25),
        )
        self.lstm = nn.LSTM(32, 24, batch_first=True)
        self.classifier = nn.Linear(24, num_classes)

    def forward(self, features):
        batch, lines, points, channels = features.shape
        encoded = self.line_encoder(
            features.reshape(batch * lines, points, channels).transpose(1, 2)
        )
        encoded = encoded.reshape(batch, lines, -1)
        sequence, _ = self.lstm(encoded)
        return self.classifier(sequence)


def softmax(values):
    values = values - values.max(axis=-1, keepdims=True)
    values = np.exp(values)
    return values / values.sum(axis=-1, keepdims=True)


def fit_temperature(logits, labels):
    # Calibration can soften overconfident logits, but this small validation
    # set is not sufficient evidence to sharpen probabilities further.
    candidates = np.exp(np.linspace(0.0, 3.0, 121))
    losses = []
    for temperature in candidates:
        probabilities = softmax(logits / temperature)
        losses.append(
            -np.mean(np.log(probabilities[np.arange(labels.size), labels] + 1e-12))
        )
    return float(candidates[int(np.argmin(losses))])


def ece(probabilities, labels, bins=10):
    confidence = probabilities.max(axis=1)
    correct = probabilities.argmax(axis=1) == labels
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (confidence > low) & (confidence <= high)
        if np.any(mask):
            total += mask.mean() * abs(correct[mask].mean() - confidence[mask].mean())
    return float(total)


def train_one(features, labels, train_indices, validation_indices, seed, max_epochs):
    torch.manual_seed(seed)
    model = ProgressiveCNNLSTM(features.shape[-1], int(labels.max()) + 1)
    optimizer = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=2e-3)
    loss_function = nn.CrossEntropyLoss()
    best_state = None
    best_loss = float("inf")
    patience = 0

    for epoch in range(max_epochs):
        model.train()
        optimizer.zero_grad()
        logits = model(features[train_indices])
        loss = sum(
            loss_function(logits[:, prefix], labels[train_indices])
            for prefix in range(logits.shape[1])
        ) / logits.shape[1]
        loss.backward()
        optimizer.step()

        model.eval()
        with torch.no_grad():
            validation_logits = model(features[validation_indices])
            validation_loss = sum(
                loss_function(
                    validation_logits[:, prefix], labels[validation_indices]
                )
                for prefix in range(validation_logits.shape[1])
            ) / validation_logits.shape[1]
        value = float(validation_loss)
        if value < best_loss - 1e-4:
            best_loss = value
            best_state = {
                key: tensor.detach().clone()
                for key, tensor in model.state_dict().items()
            }
            patience = 0
        else:
            patience += 1
        if patience >= 60:
            break

    model.load_state_dict(best_state)
    model.eval()
    return model, epoch + 1, best_loss


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--feature-cache", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--epochs", type=int, default=350)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    with np.load(args.feature_cache, allow_pickle=False) as data:
        feature_maps = np.asarray(data["feature_maps"], dtype=np.float32)
        labels_np = np.asarray(data["labels"], dtype=np.int64)
        repetitions = np.asarray(data["repetitions"], dtype=np.int64)
        class_names = np.asarray(data["class_names"])
        sample_names = np.asarray(data["sample_names"])

    torch.set_num_threads(2)
    raw_features = torch.tensor(feature_maps)
    labels = torch.tensor(labels_np, dtype=torch.long)
    ensemble_probabilities = np.zeros(
        (labels_np.size, 8, class_names.size, args.seeds), dtype=np.float32
    )
    calibrated_probabilities = np.zeros(
        (labels_np.size, 8, class_names.size), dtype=np.float32
    )
    split_details = []

    unique_groups = sorted(np.unique(repetitions))
    for test_group in unique_groups:
        validation_group = unique_groups[test_group % len(unique_groups)]
        train_mask = (repetitions != test_group) & (
            repetitions != validation_group
        )
        validation_mask = repetitions == validation_group
        test_mask = repetitions == test_group
        train_indices = np.flatnonzero(train_mask)
        validation_indices = np.flatnonzero(validation_mask)
        test_indices = np.flatnonzero(test_mask)

        mean = raw_features[train_indices].mean(dim=(0, 1, 2), keepdim=True)
        std = raw_features[train_indices].std(dim=(0, 1, 2), keepdim=True).clamp_min(
            1e-4
        )
        features = (raw_features - mean) / std
        validation_logits_by_seed = []
        test_logits_by_seed = []
        training_records = []

        for seed_index in range(args.seeds):
            seed = 11 * (seed_index + 1)
            model, epochs, validation_loss = train_one(
                features,
                labels,
                train_indices,
                validation_indices,
                seed,
                args.epochs,
            )
            with torch.no_grad():
                validation_logits = model(features[validation_indices]).numpy()
                test_logits = model(features[test_indices]).numpy()
            validation_logits_by_seed.append(validation_logits)
            test_logits_by_seed.append(test_logits)
            ensemble_probabilities[test_indices, :, :, seed_index] = softmax(
                test_logits
            )
            training_records.append(
                {
                    "seed": seed,
                    "epochs": epochs,
                    "validation_loss": validation_loss,
                }
            )

        mean_validation_logits = np.mean(validation_logits_by_seed, axis=0)
        mean_test_logits = np.mean(test_logits_by_seed, axis=0)
        temperatures = []
        for prefix in range(8):
            temperature = fit_temperature(
                mean_validation_logits[:, prefix], labels_np[validation_indices]
            )
            temperatures.append(temperature)
            calibrated_probabilities[test_indices, prefix] = softmax(
                mean_test_logits[:, prefix] / temperature
            )
        split_details.append(
            {
                "test_repetition": int(test_group),
                "validation_repetition": int(validation_group),
                "train_repetitions": sorted(
                    set(repetitions[train_indices].tolist())
                ),
                "temperatures": temperatures,
                "training": training_records,
            }
        )

    metrics = []
    for prefix in range(8):
        probabilities = calibrated_probabilities[:, prefix]
        predictions = probabilities.argmax(axis=1)
        confidence = probabilities.max(axis=1)
        correct = predictions == labels_np
        good_index = int(np.flatnonzero(class_names == "good_contact")[0])
        true_gap = labels_np != good_index
        false_safe = np.mean((predictions == good_index)[true_gap])
        target = np.eye(class_names.size)[labels_np]
        metrics.append(
            {
                "prefix_lines": prefix + 1,
                "accuracy": float(correct.mean()),
                "mean_confidence": float(confidence.mean()),
                "ece": ece(probabilities, labels_np),
                "brier": float(
                    np.mean(np.sum(np.square(probabilities - target), axis=1))
                ),
                "false_safe_rate": float(false_safe),
                "ensemble_disagreement": float(
                    ensemble_probabilities[:, prefix].std(axis=-1).mean()
                ),
            }
        )
        print(
            "CNN+LSTM prefix {}: accuracy={:.3f}, confidence={:.3f}, ECE={:.3f}".format(
                prefix + 1,
                metrics[-1]["accuracy"],
                metrics[-1]["mean_confidence"],
                metrics[-1]["ece"],
            )
        )

    with (args.output_dir / "lstm_metrics.json").open("w") as output:
        json.dump(
            {"metrics": metrics, "splits": split_details},
            output,
            indent=2,
        )
    np.savez_compressed(
        args.output_dir / "lstm_oof_predictions.npz",
        probabilities=calibrated_probabilities,
        ensemble_probabilities=ensemble_probabilities,
        labels=labels_np,
        repetitions=repetitions,
        class_names=class_names,
        sample_names=sample_names,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
