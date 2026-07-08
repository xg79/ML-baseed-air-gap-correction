import argparse
import csv
import math
import random
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
from torch import nn


SEED = 7


def truthy(value):
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_confusion(path, cm, class_names):
    rows = []
    for idx, true_name in enumerate(class_names):
        row = {"true_label": true_name}
        for pred_idx, pred_name in enumerate(class_names):
            row[f"pred_{pred_name}"] = int(cm[idx, pred_idx])
        rows.append(row)
    write_csv(path, rows, list(rows[0].keys()) if rows else ["true_label"])


def set_seed(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def normalize_group(row):
    patient = row.get("patient_id") or "no_patient"
    date = row.get("date_folder") or "no_date"
    return f"{date}::{patient}"


def label_for_task(label, task):
    if task == "binary":
        return "good_contact" if label == "good_contact" else "any_gap"

    if task == "three_way":
        if label == "good_contact":
            return "good_contact"
        if label == "middle_left_gap":
            return "middle_left_gap"
        return "other_gap"

    if task == "coarse":
        if label == "good_contact":
            return "good_contact"
        if label == "global_gap":
            return "global_gap"
        if label.endswith("_left_gap"):
            return "left_gap"
        if label.endswith("_right_gap"):
            return "right_gap"
        if label.startswith("top_"):
            return "top_gap"
        if label.startswith("bottom_"):
            return "bottom_gap"
        if label == "middle_center_gap":
            return "center_gap"
        return "other_gap"

    if task == "full":
        return label

    raise ValueError(f"Unknown task: {task}")


def class_names_for_task(labels, task):
    preferred = {
        "binary": ["good_contact", "any_gap"],
        "three_way": ["good_contact", "middle_left_gap", "other_gap"],
        "coarse": [
            "good_contact",
            "left_gap",
            "right_gap",
            "top_gap",
            "bottom_gap",
            "center_gap",
            "global_gap",
            "other_gap",
        ],
        "full": [
            "good_contact",
            "global_gap",
            "bottom_left_gap",
            "bottom_center_gap",
            "bottom_right_gap",
            "middle_left_gap",
            "middle_center_gap",
            "middle_right_gap",
            "top_left_gap",
            "top_center_gap",
            "top_right_gap",
        ],
    }[task]
    present = set(labels)
    return [name for name in preferred if name in present]


def vectorize_array(arr, stats_only=False):
    arr = np.asarray(arr, dtype=np.float32)
    if stats_only:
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
    return arr.reshape(-1).astype(np.float32)


def load_dataset(index_csv, input_key, task, stats_only):
    rows = [row for row in read_csv(index_csv) if row.get("surface_pattern_path") and not row.get("error")]
    loaded = []
    for row in rows:
        raw_label = (row.get("final_label_11class") or "").strip()
        if not raw_label or raw_label == "uncertain":
            continue
        npz_path = row["surface_pattern_path"]
        if not Path(npz_path).exists():
            continue
        data = np.load(npz_path, allow_pickle=True)
        if input_key not in data.files:
            continue
        arr = np.asarray(data[input_key], dtype=np.float32)
        loaded.append((row, arr, label_for_task(raw_label, task), normalize_group(row)))

    if not loaded:
        raise ValueError(f"No rows found for input_key={input_key}")

    shape_counts = Counter(tuple(arr.shape) for _, arr, _, _ in loaded)
    target_shape, target_shape_count = shape_counts.most_common(1)[0]
    loaded = [(row, arr, label, group) for row, arr, label, group in loaded if tuple(arr.shape) == target_shape]

    xs = [vectorize_array(arr, stats_only=stats_only) for _, arr, _, _ in loaded]
    labels = [label for _, _, label, _ in loaded]
    groups = [group for _, _, _, group in loaded]
    used_rows = [row for row, _, _, _ in loaded]
    class_names = class_names_for_task(labels, task)
    class_to_idx = {name: idx for idx, name in enumerate(class_names)}
    keep = [idx for idx, label in enumerate(labels) if label in class_to_idx]
    x = np.stack([xs[idx] for idx in keep]).astype(np.float32)
    y = np.asarray([class_to_idx[labels[idx]] for idx in keep], dtype=np.int64)
    groups = np.asarray([groups[idx] for idx in keep])
    labels = [labels[idx] for idx in keep]
    used_rows = [used_rows[idx] for idx in keep]
    return x, y, groups, labels, class_names, used_rows


def stratified_group_folds(y, groups, n_splits):
    unique_groups = sorted(set(groups))
    n_classes = int(np.max(y)) + 1
    group_counts = {}
    group_sizes = {}
    for group in unique_groups:
        idx = np.flatnonzero(groups == group)
        counts = np.bincount(y[idx], minlength=n_classes).astype(np.float64)
        group_counts[group] = counts
        group_sizes[group] = len(idx)

    global_counts = np.bincount(y, minlength=n_classes).astype(np.float64)
    target_counts = global_counts / n_splits
    target_size = len(y) / n_splits
    fold_counts = [np.zeros(n_classes, dtype=np.float64) for _ in range(n_splits)]
    fold_sizes = [0 for _ in range(n_splits)]
    fold_groups = [set() for _ in range(n_splits)]

    def group_sort_key(group):
        counts = group_counts[group]
        return (-np.max(counts), -np.sum(counts), group)

    for group in sorted(unique_groups, key=group_sort_key):
        counts = group_counts[group]
        best_fold = None
        best_score = None
        for fold_idx in range(n_splits):
            new_counts = fold_counts[fold_idx] + counts
            class_score = np.sum(((new_counts - target_counts) ** 2) / np.maximum(target_counts, 1.0))
            size_score = ((fold_sizes[fold_idx] + group_sizes[group] - target_size) ** 2) / max(target_size, 1.0)
            score = class_score + 0.25 * size_score
            if best_score is None or score < best_score:
                best_score = score
                best_fold = fold_idx
        fold_groups[best_fold].add(group)
        fold_counts[best_fold] += counts
        fold_sizes[best_fold] += group_sizes[group]

    folds = []
    all_indices = np.arange(len(y))
    for fold_idx in range(n_splits):
        test_mask = np.asarray([group in fold_groups[fold_idx] for group in groups])
        test_idx = all_indices[test_mask]
        train_idx = all_indices[~test_mask]
        folds.append((train_idx, test_idx, sorted(fold_groups[fold_idx])))
    return folds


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


def standardize(train_x, test_x):
    mean = train_x.mean(axis=0, keepdims=True)
    std = train_x.std(axis=0, keepdims=True)
    std[std < 1e-6] = 1.0
    return (train_x - mean) / std, (test_x - mean) / std, mean.squeeze(0), std.squeeze(0)


def train_torch_classifier(train_x, train_y, n_classes, model_kind, epochs, lr, weight_decay, device):
    input_dim = train_x.shape[1]
    if model_kind == "linear":
        model = LinearClassifier(input_dim, n_classes)
    elif model_kind == "mlp":
        model = MLPClassifier(input_dim, n_classes)
    else:
        raise ValueError(model_kind)
    model.to(device)

    counts = np.bincount(train_y, minlength=n_classes).astype(np.float32)
    weights = np.zeros(n_classes, dtype=np.float32)
    nonzero = counts > 0
    weights[nonzero] = counts.sum() / (float(np.count_nonzero(nonzero)) * counts[nonzero])
    weights[~nonzero] = 0.0
    criterion = nn.CrossEntropyLoss(weight=torch.tensor(weights, dtype=torch.float32, device=device))
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)

    x_tensor = torch.tensor(train_x, dtype=torch.float32, device=device)
    y_tensor = torch.tensor(train_y, dtype=torch.long, device=device)
    model.train()
    for _ in range(epochs):
        optimizer.zero_grad(set_to_none=True)
        loss = criterion(model(x_tensor), y_tensor)
        loss.backward()
        optimizer.step()
    return model


def predict(model, x, device):
    model.eval()
    with torch.no_grad():
        logits = model(torch.tensor(x, dtype=torch.float32, device=device))
        probs = torch.softmax(logits, dim=1).cpu().numpy()
    return np.argmax(probs, axis=1), probs


def confusion_matrix(y_true, y_pred, n_classes):
    cm = np.zeros((n_classes, n_classes), dtype=np.int64)
    for true, pred in zip(y_true, y_pred):
        cm[int(true), int(pred)] += 1
    return cm


def metrics_from_cm(cm):
    support = cm.sum(axis=1)
    pred_support = cm.sum(axis=0)
    tp = np.diag(cm).astype(np.float64)
    total = cm.sum()
    accuracy = float(tp.sum() / total) if total else 0.0
    recall = np.divide(tp, support, out=np.zeros_like(tp), where=support > 0)
    precision = np.divide(tp, pred_support, out=np.zeros_like(tp), where=pred_support > 0)
    f1 = np.divide(2 * precision * recall, precision + recall, out=np.zeros_like(tp), where=(precision + recall) > 0)
    present = support > 0
    balanced_accuracy = float(np.mean(recall[present])) if np.any(present) else 0.0
    macro_f1 = float(np.mean(f1[present])) if np.any(present) else 0.0
    return {
        "accuracy": accuracy,
        "balanced_accuracy": balanced_accuracy,
        "macro_f1": macro_f1,
        "support": support,
        "recall": recall,
        "precision": precision,
        "f1": f1,
    }


def evaluate_setting(x, y, groups, class_names, args):
    n_classes = len(class_names)
    folds = stratified_group_folds(y, groups, args.folds)
    all_pred = np.zeros_like(y)
    fold_rows = []
    device = torch.device(args.device)

    for fold_idx, (train_idx, test_idx, fold_groups) in enumerate(folds, start=1):
        train_x, test_x, mean, std = standardize(x[train_idx], x[test_idx])
        model = train_torch_classifier(
            train_x,
            y[train_idx],
            n_classes,
            args.model,
            args.epochs,
            args.lr,
            args.weight_decay,
            device,
        )
        pred, _ = predict(model, test_x, device)
        all_pred[test_idx] = pred
        cm = confusion_matrix(y[test_idx], pred, n_classes)
        metrics = metrics_from_cm(cm)
        fold_rows.append(
            {
                "fold": fold_idx,
                "n_train": len(train_idx),
                "n_test": len(test_idx),
                "test_groups": ";".join(fold_groups),
                "accuracy": f"{metrics['accuracy']:.6f}",
                "balanced_accuracy": f"{metrics['balanced_accuracy']:.6f}",
                "macro_f1": f"{metrics['macro_f1']:.6f}",
            }
        )

    cm_all = confusion_matrix(y, all_pred, n_classes)
    return cm_all, metrics_from_cm(cm_all), fold_rows, all_pred


def train_final_model(x, y, n_classes, args):
    x_std, _, mean, std = standardize(x, x)
    device = torch.device(args.device)
    model = train_torch_classifier(
        x_std,
        y,
        n_classes,
        args.model,
        args.final_epochs,
        args.lr,
        args.weight_decay,
        device,
    )
    return model, mean.astype(np.float32), std.astype(np.float32)


def class_distribution(labels):
    return Counter(labels)


def run_one(task, input_key, stats_only, args, run_dir):
    x, y, groups, labels, class_names, used_rows = load_dataset(args.index, input_key, task, stats_only)
    if len(class_names) < 2:
        raise ValueError(f"Task {task} has fewer than 2 classes for {input_key}")

    cm, metrics, fold_rows, pred_idx = evaluate_setting(x, y, groups, class_names, args)

    suffix = f"{task}__{input_key}{'__stats' if stats_only else ''}"
    confusion_path = run_dir / f"confusion__{suffix}.csv"
    fold_path = run_dir / f"folds__{suffix}.csv"
    write_confusion(confusion_path, cm, class_names)
    write_csv(fold_path, fold_rows, list(fold_rows[0].keys()) if fold_rows else [])

    pred_rows = []
    for row, true_idx, pred in zip(used_rows, y, pred_idx):
        pred_rows.append(
            {
                "scan_id": row["scan_id"],
                "group": normalize_group(row),
                "true_label": class_names[int(true_idx)],
                "pred_label": class_names[int(pred)],
                "correct": str(int(true_idx) == int(pred)).lower(),
                "relative_path": row.get("relative_path", ""),
                "surface_pattern_path": row.get("surface_pattern_path", ""),
            }
        )
    pred_path = run_dir / f"predictions__{suffix}.csv"
    write_csv(pred_path, pred_rows, list(pred_rows[0].keys()) if pred_rows else [])

    if args.save_final:
        model, mean, std = train_final_model(x, y, len(class_names), args)
        model_path = run_dir / f"model__{suffix}.pt"
        torch.save(
            {
                "model_state_dict": model.state_dict(),
                "model_kind": args.model,
                "input_dim": int(x.shape[1]),
                "class_names": class_names,
                "task": task,
                "input_key": input_key,
                "stats_only": stats_only,
                "mean": mean,
                "std": std,
                "label_counts": dict(class_distribution(labels)),
            },
            model_path,
        )
    else:
        model_path = ""

    return {
        "task": task,
        "input_key": input_key,
        "stats_only": str(stats_only).lower(),
        "model": args.model,
        "n_samples": len(y),
        "n_groups": len(set(groups)),
        "n_features": x.shape[1],
        "n_classes": len(class_names),
        "class_names": ";".join(class_names),
        "label_counts": "; ".join(f"{k}:{v}" for k, v in class_distribution(labels).most_common()),
        "accuracy": f"{metrics['accuracy']:.6f}",
        "balanced_accuracy": f"{metrics['balanced_accuracy']:.6f}",
        "macro_f1": f"{metrics['macro_f1']:.6f}",
        "confusion_csv": str(confusion_path),
        "fold_csv": str(fold_path),
        "prediction_csv": str(pred_path),
        "model_path": str(model_path),
    }


def write_report(run_dir, summary_rows, args):
    lines = [
        "# Surface Pattern Baseline Training Report",
        "",
        f"Generated: {datetime.now().isoformat(timespec='seconds')}",
        "",
        "## Setup",
        "",
        f"- Model: `{args.model}`",
        f"- Folds: `{args.folds}` grouped by date/patient",
        f"- Epochs per fold: `{args.epochs}`",
        f"- Final model epochs: `{args.final_epochs}`",
        f"- Device: `{args.device}`",
        "",
        "## Results",
        "",
        "| task | input | stats | samples | classes | accuracy | balanced accuracy | macro F1 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in sorted(summary_rows, key=lambda r: (r["task"], -float(r["balanced_accuracy"]))):
        lines.append(
            f"| {row['task']} | {row['input_key']} | {row['stats_only']} | {row['n_samples']} | "
            f"{row['n_classes']} | {row['accuracy']} | {row['balanced_accuracy']} | {row['macro_f1']} |"
        )

    lines.extend(
        [
            "",
            "## Notes",
            "",
            "- These are first-pass baselines, not final robot-policy metrics.",
            "- The split is grouped by date/patient to reduce ROI/control leakage from the same patient.",
            "- Full 11-class performance is expected to be unstable because several classes have fewer than 5 examples.",
            "- `pattern_first_N_lines` tests early-scan prediction. `pattern_grid_16` tests arbitrary pattern extraction from the interpolated surface.",
            "",
        ]
    )
    (run_dir / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", default="analysis/hospital_data/surface_pattern_index.csv")
    parser.add_argument(
        "--out-dir",
        default="analysis/hospital_data/model_runs",
    )
    parser.add_argument("--run-name", default="")
    parser.add_argument("--tasks", default="binary,three_way,coarse,full")
    parser.add_argument(
        "--input-keys",
        default="pattern_first_1_lines,pattern_first_2_lines,pattern_first_4_lines,pattern_first_8_lines,pattern_grid_16",
    )
    parser.add_argument("--include-stats", action="store_true", default=True)
    parser.add_argument("--raw-only", action="store_true")
    parser.add_argument("--model", choices=["linear", "mlp"], default="linear")
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--epochs", type=int, default=450)
    parser.add_argument("--final-epochs", type=int, default=700)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-2)
    parser.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    parser.add_argument("--save-final", action="store_true", default=True)
    args = parser.parse_args()

    set_seed(SEED)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_name = args.run_name or f"surface_baseline_{timestamp}"
    run_dir = Path(args.out_dir) / run_name
    run_dir.mkdir(parents=True, exist_ok=True)

    tasks = [part.strip() for part in args.tasks.split(",") if part.strip()]
    input_keys = [part.strip() for part in args.input_keys.split(",") if part.strip()]

    summary_rows = []
    for task in tasks:
        for input_key in input_keys:
            feature_modes = [False] if args.raw_only else [False, True]
            for stats_only in feature_modes:
                try:
                    row = run_one(task, input_key, stats_only, args, run_dir)
                    summary_rows.append(row)
                    print(
                        f"{task} {input_key} stats={stats_only}: "
                        f"acc={row['accuracy']} bal={row['balanced_accuracy']} f1={row['macro_f1']}"
                    )
                except Exception as exc:
                    error_row = {
                        "task": task,
                        "input_key": input_key,
                        "stats_only": str(stats_only).lower(),
                        "model": args.model,
                        "n_samples": "",
                        "n_groups": "",
                        "n_features": "",
                        "n_classes": "",
                        "class_names": "",
                        "label_counts": "",
                        "accuracy": "",
                        "balanced_accuracy": "",
                        "macro_f1": "",
                        "confusion_csv": "",
                        "fold_csv": "",
                        "prediction_csv": "",
                        "model_path": "",
                        "error": repr(exc),
                    }
                    summary_rows.append(error_row)
                    print(f"ERROR {task} {input_key} stats={stats_only}: {exc}")

    fieldnames = [
        "task",
        "input_key",
        "stats_only",
        "model",
        "n_samples",
        "n_groups",
        "n_features",
        "n_classes",
        "class_names",
        "label_counts",
        "accuracy",
        "balanced_accuracy",
        "macro_f1",
        "confusion_csv",
        "fold_csv",
        "prediction_csv",
        "model_path",
    ]
    if any("error" in row for row in summary_rows):
        fieldnames.append("error")
    write_csv(run_dir / "metrics_summary.csv", summary_rows, fieldnames)
    write_report(run_dir, [row for row in summary_rows if row.get("accuracy")], args)
    print(f"wrote {run_dir / 'metrics_summary.csv'}")
    print(f"wrote {run_dir / 'REPORT.md'}")


if __name__ == "__main__":
    main()
