# scripts/04_evaluate_lstm.py

import argparse
import numpy as np
import torch
import torch.nn as nn


class AirGapLSTMClassifier(nn.Module):
    def __init__(self, input_dim, hidden_dim=64, num_layers=1, num_classes=6):
        super().__init__()

        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
        )

        self.classifier = nn.Sequential(
            nn.Linear(hidden_dim, 64),
            nn.ReLU(),
            nn.Linear(64, num_classes),
        )

    def forward(self, x):
        lstm_out, (h_n, c_n) = self.lstm(x)
        final_hidden = h_n[-1]
        logits = self.classifier(final_hidden)
        return logits


def confusion_matrix(y_true, y_pred, num_classes):
    matrix = np.zeros((num_classes, num_classes), dtype=np.int64)
    for true_label, predicted_label in zip(y_true, y_pred):
        matrix[int(true_label), int(predicted_label)] += 1
    return matrix


def classification_report(y_true, y_pred, class_names):
    matrix = confusion_matrix(y_true, y_pred, len(class_names))
    lines = ["class                    precision    recall  f1-score   support"]

    for class_id, class_name in enumerate(class_names):
        true_positive = matrix[class_id, class_id]
        predicted = matrix[:, class_id].sum()
        support = matrix[class_id].sum()
        precision = true_positive / predicted if predicted else 0.0
        recall = true_positive / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        lines.append(
            f"{class_name:24s} {precision:9.3f} {recall:9.3f} "
            f"{f1:9.3f} {support:9d}"
        )

    accuracy = np.mean(y_true == y_pred) if len(y_true) else 0.0
    lines.append(f"\naccuracy: {accuracy:.3f} ({np.sum(y_true == y_pred)}/{len(y_true)})")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=str, required=True)
    parser.add_argument("--model", type=str, default="models/best_lstm_classifier.pt")
    parser.add_argument("--full", action="store_true", help="Evaluate all samples instead of the holdout set")

    args = parser.parse_args()

    data = np.load(args.dataset, allow_pickle=True)

    checkpoint = torch.load(args.model, map_location="cpu")
    X = data["X"].astype(np.float32)
    y = data["y"]

    mean = checkpoint["mean"].numpy()
    std = checkpoint["std"].numpy()
    X = (X - mean) / std

    if not args.full:
        indices = checkpoint["test_indices"].numpy()
        X = X[indices]
        y = y[indices]
        print(f"Evaluating holdout set ({len(indices)} samples).")
    else:
        print(f"Evaluating full dataset ({len(y)} samples).")

    X = torch.tensor(X, dtype=torch.float32)

    model = AirGapLSTMClassifier(
        input_dim=checkpoint["input_dim"],
        num_classes=checkpoint["num_classes"],
    )

    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()

    with torch.no_grad():
        logits = model(X)
        probs = torch.softmax(logits, dim=1)
        pred = torch.argmax(probs, dim=1).numpy()
        confidence = torch.max(probs, dim=1).values.numpy()

    class_names = [
        "no_gap",
        "left",
        "right",
        "top",
        "bottom",
        "global_or_unclear",
    ]

    print("Confusion matrix:")
    print(confusion_matrix(y, pred, len(class_names)))

    print("\nClassification report:")
    print(classification_report(y, pred, class_names))

    print("\nMean confidence:", confidence.mean())


if __name__ == "__main__":
    main()
