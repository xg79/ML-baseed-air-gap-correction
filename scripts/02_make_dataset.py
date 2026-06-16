# scripts/02_make_dataset.py

import os
import glob
import numpy as np
from scipy.interpolate import interp1d


def resample_sequence(seq, target_len):
    """
    Resample a variable-length sequence to fixed length.
    seq shape: N x D
    output shape: target_len x D
    """

    seq = np.asarray(seq, dtype=np.float32)

    n, d = seq.shape

    if n == target_len:
        return seq

    old_idx = np.linspace(0, 1, n)
    new_idx = np.linspace(0, 1, target_len)

    out = np.zeros((target_len, d), dtype=np.float32)

    for j in range(d):
        f = interp1d(old_idx, seq[:, j], kind="linear", fill_value="extrapolate")
        out[:, j] = f(new_idx)

    return out


def main():
    feature_root = "data/processed/features"
    out_root = "data/processed/lstm_dataset"
    os.makedirs(out_root, exist_ok=True)

    feature_files = glob.glob(os.path.join(feature_root, "*_features.npz"))

    edge_points = 50

    datasets = {
        "1edge": {"X": [], "y": [], "centroid": [], "source": []},
        "2edge": {"X": [], "y": [], "centroid": [], "source": []},
        "3edge": {"X": [], "y": [], "centroid": [], "source": []},
    }

    for path in feature_files:
        data = np.load(path, allow_pickle=True)

        features = data["features"]      # N x D
        label = int(data["label"])
        centroid = data["centroid"]

        n = len(features)

        if n < 20:
            print(f"Skipping too-short scan: {path}")
            continue

        # Split the full perimeter sequence into 4 approximate edges
        # This assumes your scan order is four boundary lines.
        split_edges = np.array_split(features, 4)

        edge1 = resample_sequence(split_edges[0], edge_points)
        edge2 = resample_sequence(split_edges[1], edge_points)
        edge3 = resample_sequence(split_edges[2], edge_points)

        x_1edge = edge1
        x_2edge = np.concatenate([edge1, edge2], axis=0)
        x_3edge = np.concatenate([edge1, edge2, edge3], axis=0)

        for key, x in [
            ("1edge", x_1edge),
            ("2edge", x_2edge),
            ("3edge", x_3edge),
        ]:
            datasets[key]["X"].append(x)
            datasets[key]["y"].append(label)
            datasets[key]["centroid"].append(centroid)
            datasets[key]["source"].append(path)

    for key in datasets:
        X = np.asarray(datasets[key]["X"], dtype=np.float32)
        y = np.asarray(datasets[key]["y"], dtype=np.int64)
        centroids = np.asarray(datasets[key]["centroid"], dtype=np.float32)
        sources = np.asarray(datasets[key]["source"])

        out_path = os.path.join(out_root, f"{key}_dataset.npz")

        np.savez(
            out_path,
            X=X,
            y=y,
            centroids=centroids,
            sources=sources,
        )

        print(f"Saved {key}: X={X.shape}, y={y.shape}, path={out_path}")


if __name__ == "__main__":
    main()
