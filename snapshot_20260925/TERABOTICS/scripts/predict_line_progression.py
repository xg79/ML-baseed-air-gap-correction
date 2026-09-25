import argparse
import csv
from pathlib import Path

import numpy as np
import torch
from torch import nn


class LinearClassifier(nn.Module):
    def __init__(self, input_dim, n_classes):
        super().__init__()
        self.linear = nn.Linear(input_dim, n_classes)

    def forward(self, x):
        return self.linear(x)


class MLPClassifier(nn.Module):
    def __init__(self, input_dim, n_classes, hidden_dim=64, dropout=0.2):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, n_classes),
        )

    def forward(self, x):
        return self.net(x)


def vectorize_stats(arr):
    arr = np.asarray(arr, dtype=np.float32)
    flat_per_channel = arr.reshape(arr.shape[0], -1)
    stats = [
        np.mean(flat_per_channel, axis=1),
        np.std(flat_per_channel, axis=1),
        np.min(flat_per_channel, axis=1),
        np.max(flat_per_channel, axis=1),
        np.quantile(flat_per_channel, 0.1, axis=1),
        np.quantile(flat_per_channel, 0.25, axis=1),
        np.quantile(flat_per_channel, 0.5, axis=1),
        np.quantile(flat_per_channel, 0.75, axis=1),
        np.quantile(flat_per_channel, 0.9, axis=1),
    ]
    return np.concatenate(stats, axis=0).astype(np.float32)


def load_model(checkpoint_path):
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    input_dim = int(checkpoint["input_dim"])
    class_names = list(checkpoint["class_names"])
    if checkpoint.get("model_kind") == "mlp":
        model = MLPClassifier(input_dim, len(class_names))
    else:
        model = LinearClassifier(input_dim, len(class_names))
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()
    return model, checkpoint


def predict_one(model, checkpoint, features):
    mean = np.asarray(checkpoint["mean"], dtype=np.float32)
    std = np.asarray(checkpoint["std"], dtype=np.float32)
    std[std < 1e-6] = 1.0
    x = (features - mean) / std
    with torch.no_grad():
        logits = model(torch.tensor(x[None, :], dtype=torch.float32))
        probs = torch.softmax(logits, dim=1).numpy()[0]
    class_names = list(checkpoint["class_names"])
    pred_idx = int(np.argmax(probs))
    return class_names[pred_idx], {class_names[idx]: float(prob) for idx, prob in enumerate(probs)}


def write_csv(path, rows):
    if not path:
        return
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("surface_pattern_npz")
    parser.add_argument(
        "--model-dir",
        default="analysis/hospital_data/model_runs/surface_zigzag8_progression_linear_binary",
    )
    parser.add_argument("--output", default="")
    parser.add_argument("--pattern-prefix", default="pattern_zigzag8_first")
    parser.add_argument("--model-prefix", default="pattern_zigzag8_first")
    parser.add_argument("--max-lines", type=int, default=8)
    args = parser.parse_args()

    data = np.load(args.surface_pattern_npz, allow_pickle=True)
    rows = []
    for line_count in range(1, args.max_lines + 1):
        key = f"{args.pattern_prefix}_{line_count}_lines"
        model_path = (
            Path(args.model_dir)
            / f"model__binary__{args.model_prefix}_{line_count}_lines__stats.pt"
        )
        if key not in data.files or not model_path.exists():
            continue

        features = vectorize_stats(data[key])
        model, checkpoint = load_model(model_path)
        pred_label, probs = predict_one(model, checkpoint, features)
        rows.append(
            {
                "line_count": line_count,
                "pred_label": pred_label,
                "confidence": f"{max(probs.values()):.6f}",
                "prob_good_contact": f"{probs.get('good_contact', 0.0):.6f}",
                "prob_any_gap": f"{probs.get('any_gap', 0.0):.6f}",
                "model_path": str(model_path),
            }
        )

    if not rows:
        raise SystemExit("No line predictions were produced. Check input npz and model directory.")

    write_csv(args.output, rows)
    for row in rows:
        print(
            f"line {row['line_count']:>2}: {row['pred_label']} "
            f"conf={row['confidence']} "
            f"P(good)={row['prob_good_contact']} P(gap)={row['prob_any_gap']}"
        )


if __name__ == "__main__":
    main()
