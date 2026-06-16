# scripts/03_train_lstm.py

import os
import argparse
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import TensorDataset, DataLoader, Subset


class AirGapLSTMClassifier(nn.Module):
    def __init__(self, input_dim, hidden_dim=64, num_layers=1, num_classes=6, dropout=0.0):
        super().__init__()

        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )

        self.classifier = nn.Sequential(
            nn.Linear(hidden_dim, 64),
            nn.ReLU(),
            nn.Linear(64, num_classes),
        )

    def forward(self, x):
        # x shape: batch x sequence_length x input_dim

        lstm_out, (h_n, c_n) = self.lstm(x)

        # Use final hidden state from last LSTM layer
        final_hidden = h_n[-1]

        logits = self.classifier(final_hidden)

        return logits


def stratified_holdout_indices(y, seed=42):
    rng = np.random.default_rng(seed)
    train_indices = []
    test_indices = []

    for class_id in np.unique(y):
        class_indices = np.flatnonzero(y == class_id)
        shuffled = rng.permutation(class_indices)
        test_indices.append(int(shuffled[0]))
        train_indices.extend(int(idx) for idx in shuffled[1:])

    return np.asarray(train_indices), np.asarray(test_indices)


def train(dataset_path, epochs=100, batch_size=16, lr=1e-3, model_path="models/best_lstm_classifier.pt"):
    data = np.load(dataset_path, allow_pickle=True)

    X = data["X"].astype(np.float32)
    y = data["y"]

    print("Dataset:", dataset_path)
    print("X shape:", X.shape)
    print("y shape:", y.shape)
    print("Class counts:", np.bincount(y, minlength=6))

    train_indices, test_indices = stratified_holdout_indices(y)
    train_points = X[train_indices].reshape(-1, X.shape[-1])
    mean = train_points.mean(axis=0)
    std = train_points.std(axis=0) + 1e-8
    X = (X - mean) / std

    torch.manual_seed(42)
    X_tensor = torch.tensor(X, dtype=torch.float32)
    y_tensor = torch.tensor(y, dtype=torch.long)

    dataset = TensorDataset(X_tensor, y_tensor)
    train_set = Subset(dataset, train_indices.tolist())
    test_set = Subset(dataset, test_indices.tolist())

    train_loader = DataLoader(
        train_set,
        batch_size=batch_size,
        shuffle=True,
        generator=torch.Generator().manual_seed(42),
    )
    test_loader = DataLoader(test_set, batch_size=batch_size, shuffle=False)
    print("Train samples:", len(train_set), "Holdout samples:", len(test_set))
    print("Holdout classes:", y[test_indices])

    input_dim = X.shape[-1]
    num_classes = 6

    model = AirGapLSTMClassifier(
        input_dim=input_dim,
        hidden_dim=64,
        num_layers=1,
        num_classes=num_classes,
    )

    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)

    best_acc = -1.0

    for epoch in range(1, epochs + 1):
        model.train()

        total_loss = 0.0

        for batch_x, batch_y in train_loader:
            logits = model(batch_x)
            loss = criterion(logits, batch_y)

            optimizer.zero_grad()
            loss.backward()
            optimizer.step()

            total_loss += loss.item()

        model.eval()
        correct = 0
        total = 0

        with torch.no_grad():
            for batch_x, batch_y in test_loader:
                logits = model(batch_x)
                pred = torch.argmax(logits, dim=1)

                correct += (pred == batch_y).sum().item()
                total += batch_y.numel()

        acc = correct / max(total, 1)

        if acc > best_acc:
            best_acc = acc

            model_dir = os.path.dirname(model_path)
            if model_dir:
                os.makedirs(model_dir, exist_ok=True)

            torch.save(
                {
                    "model_state_dict": model.state_dict(),
                    "input_dim": input_dim,
                    "num_classes": num_classes,
                    "dataset_path": dataset_path,
                    "test_indices": torch.tensor(test_indices, dtype=torch.long),
                    "mean": torch.tensor(mean, dtype=torch.float32),
                    "std": torch.tensor(std, dtype=torch.float32),
                    "best_accuracy": best_acc,
                },
                model_path,
            )

        print(f"Epoch {epoch:03d} | loss={total_loss:.4f} | test_acc={acc:.3f} | best={best_acc:.3f}")

    print("Training finished. Best accuracy:", best_acc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=str, default="data/processed/lstm_dataset/2edge_dataset.npz")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--batch_size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--model", type=str, default="models/best_lstm_classifier.pt")

    args = parser.parse_args()

    train(
        dataset_path=args.dataset,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        model_path=args.model,
    )
