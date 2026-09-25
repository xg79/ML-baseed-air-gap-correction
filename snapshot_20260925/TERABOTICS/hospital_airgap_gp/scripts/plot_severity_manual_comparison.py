#!/usr/bin/env python3
"""Compare complete hospital THz severity fields with manual scan labels.

The manual labels identify good contact, global gap, or one 3x3 location. They
are not pixel-level masks. Endoscope images are shown as visual evidence only;
they are not registered to the stage coordinate frame.
"""

import argparse
import csv
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Rectangle
import numpy as np

from gp_common import load_severity_dataset
from route_common import build_replay_surface


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LABELS = (
    PROJECT_ROOT
    / "analysis"
    / "hospital_data"
    / "hospital_final_labels_grid11_curated.csv"
)
DEFAULT_SEVERITY_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "gp_outputs"
    / "severity"
)
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "hospital_airgap_gp"
    / "results"
    / "severity_manual_comparison"
)

CELL_X = ["left", "center", "right"]
CELL_Y = ["bottom", "middle", "top"]
LABEL_ORDER = [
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
]
LABEL_ABBREVIATIONS = {
    "good_contact": "good",
    "global_gap": "global",
    "bottom_left_gap": "BL",
    "bottom_center_gap": "BC",
    "bottom_right_gap": "BR",
    "middle_left_gap": "ML",
    "middle_center_gap": "MC",
    "middle_right_gap": "MR",
    "top_left_gap": "TL",
    "top_center_gap": "TC",
    "top_right_gap": "TR",
}


def load_manual_rows(path):
    with Path(path).open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    return [
        row
        for row in rows
        if row.get("region_type") in {"control", "ROI"}
        and row.get("final_label_valid", "").lower() == "true"
        and row.get("final_label_source") == "manual"
    ]


def find_endoscope_photo(row):
    directory = (
        PROJECT_ROOT
        / row["date_folder"]
        / row["patient_id"]
        / "_airgap_review"
        / "external_photos"
    )
    if not directory.exists():
        return None
    region = row["region_type"].lower()
    candidates = [
        path
        for path in directory.iterdir()
        if path.is_file()
        and "endoscope" in path.stem.lower()
        and region in path.stem.lower()
        and path.suffix.lower() in {".jpg", ".jpeg", ".png"}
    ]
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda path: (
            "processed" not in path.stem.lower(),
            len(path.name),
            path.name.lower(),
        ),
    )[0]


def severity_descriptor(coords, severity, threshold, min_fraction, global_fraction):
    coords = np.asarray(coords, dtype=np.float64)
    severity = np.asarray(severity, dtype=np.float64)
    gap_mask = severity > threshold
    gap_fraction = float(np.mean(gap_mask))
    weights = np.maximum(severity - threshold, 0.0)
    total = float(np.sum(weights))
    centroid = None if total <= 1e-12 else np.sum(
        coords * weights[:, None], axis=0
    ) / total

    if centroid is None or gap_fraction < min_fraction:
        label = "good_contact"
    elif gap_fraction >= global_fraction:
        label = "global_gap"
    else:
        minimum = np.min(coords, axis=0)
        span = np.maximum(np.ptp(coords, axis=0), 1e-9)
        normalized = np.clip((centroid - minimum) / span, 0.0, 1.0 - 1e-12)
        x_bin = min(2, int(normalized[0] * 3.0))
        y_bin = min(2, int(normalized[1] * 3.0))
        label = f"{CELL_Y[y_bin]}_{CELL_X[x_bin]}_gap"
    return {
        "label": label,
        "gap_fraction": gap_fraction,
        "gap_point_count": int(np.sum(gap_mask)),
        "centroid": centroid,
    }


def label_cell_bounds(label, bounds):
    if label in {"good_contact", "global_gap"}:
        return None
    base_label = label[:-4] if label.endswith("_gap") else label
    parts = base_label.split("_")
    if len(parts) != 2 or parts[0] not in CELL_Y or parts[1] not in CELL_X:
        return None
    xmin, xmax, ymin, ymax = bounds
    x_edges = np.linspace(xmin, xmax, 4)
    y_edges = np.linspace(ymin, ymax, 4)
    x_index = CELL_X.index(parts[1])
    y_index = CELL_Y.index(parts[0])
    return (
        float(x_edges[x_index]),
        float(x_edges[x_index + 1]),
        float(y_edges[y_index]),
        float(y_edges[y_index + 1]),
    )


def draw_manual_overlay(axis, label, bounds):
    xmin, xmax, ymin, ymax = bounds
    x_edges = np.linspace(xmin, xmax, 4)
    y_edges = np.linspace(ymin, ymax, 4)
    for value in x_edges[1:-1]:
        axis.axvline(value, color="white", linewidth=0.8, alpha=0.7)
    for value in y_edges[1:-1]:
        axis.axhline(value, color="white", linewidth=0.8, alpha=0.7)
    if label == "global_gap":
        axis.add_patch(
            Rectangle(
                (xmin, ymin),
                xmax - xmin,
                ymax - ymin,
                fill=False,
                edgecolor="#00e5ff",
                linewidth=3.0,
                linestyle="--",
            )
        )
        return
    cell = label_cell_bounds(label, bounds)
    if cell is None:
        return
    x0, x1, y0, y1 = cell
    axis.add_patch(
        Rectangle(
            (x0, y0),
            x1 - x0,
            y1 - y0,
            fill=False,
            edgecolor="#00e5ff",
            linewidth=3.0,
            linestyle="--",
        )
    )


def make_surface(dataset, resolution=150):
    coords = dataset["coords"]
    severity = dataset["severity"]
    xmin, ymin = np.min(coords, axis=0)
    xmax, ymax = np.max(coords, axis=0)
    x_axis = np.linspace(xmin, xmax, resolution)
    y_axis = np.linspace(ymin, ymax, resolution)
    xx, yy = np.meshgrid(x_axis, y_axis)
    query = np.column_stack([xx.ravel(), yy.ravel()])
    values = build_replay_surface(coords, severity)(query).reshape(xx.shape)
    return xx, yy, values, (float(xmin), float(xmax), float(ymin), float(ymax))


def draw_manual_panel(axis, manual_label, predicted_label, row, descriptor):
    axis.set_xlim(0, 3)
    axis.set_ylim(0, 3)
    axis.set_aspect("equal")
    axis.set_xticks([0.5, 1.5, 2.5], CELL_X)
    axis.set_yticks([0.5, 1.5, 2.5], CELL_Y)
    for value in (1.0, 2.0):
        axis.axvline(value, color="0.7", linewidth=1.0)
        axis.axhline(value, color="0.7", linewidth=1.0)
    axis.set_title("Manual scan-level reference")
    axis.set_facecolor("#f2f2f2")
    if manual_label == "global_gap":
        axis.add_patch(Rectangle((0, 0), 3, 3, color="#fdae61", alpha=0.75))
        axis.text(1.5, 1.5, "GLOBAL", ha="center", va="center", weight="bold")
    elif manual_label == "good_contact":
        axis.add_patch(Rectangle((0, 0), 3, 3, color="#66bd63", alpha=0.65))
        axis.text(1.5, 1.5, "GOOD CONTACT", ha="center", va="center", weight="bold")
    else:
        cell = label_cell_bounds(manual_label, (0.0, 3.0, 0.0, 3.0))
        if cell is not None:
            x0, x1, y0, y1 = cell
            axis.add_patch(
                Rectangle((x0, y0), x1 - x0, y1 - y0, color="#f46d43", alpha=0.8)
            )
    artifact = row.get("manual_artifact_type") or "none recorded"
    exact = manual_label == predicted_label
    text = (
        f"Manual: {manual_label}\n"
        f"Severity rule: {predicted_label}\n"
        f"Exact 11-class match: {'yes' if exact else 'no'}\n"
        f"Thresholded fraction: {descriptor['gap_fraction']:.3f}\n"
        f"Manual artifact: {artifact}"
    )
    axis.text(
        0.0,
        -0.42,
        text,
        transform=axis.transAxes,
        ha="left",
        va="top",
        fontsize=9,
    )


def plot_comparison(dataset, row, photo_path, descriptor, threshold, output_path):
    coords = dataset["coords"]
    severity = dataset["severity"]
    manual_label = row["final_label_11class"]
    xx, yy, surface, bounds = make_surface(dataset)

    figure, axes = plt.subplots(1, 4, figsize=(19, 5.5), constrained_layout=True)
    photo_axis, severity_axis, mask_axis, manual_axis = axes

    if photo_path is None:
        photo_axis.text(
            0.5,
            0.5,
            "No matched endoscope image",
            ha="center",
            va="center",
            transform=photo_axis.transAxes,
        )
    else:
        try:
            photo_axis.imshow(plt.imread(photo_path))
        except Exception as exc:
            photo_axis.text(
                0.5,
                0.5,
                f"Could not load image\n{type(exc).__name__}",
                ha="center",
                va="center",
                transform=photo_axis.transAxes,
            )
    photo_axis.set_title("Endoscope evidence (not registered)")
    photo_axis.axis("off")

    severity_image = severity_axis.pcolormesh(
        xx,
        yy,
        surface,
        shading="auto",
        cmap="magma",
        vmin=0.0,
        vmax=4.0,
    )
    severity_axis.contour(
        xx,
        yy,
        surface,
        levels=[threshold],
        colors=["white"],
        linewidths=1.2,
    )
    if descriptor["centroid"] is not None:
        severity_axis.scatter(
            descriptor["centroid"][0],
            descriptor["centroid"][1],
            marker="x",
            color="#00e5ff",
            s=90,
            linewidths=2.2,
            zorder=5,
        )
    draw_manual_overlay(severity_axis, manual_label, bounds)
    figure.colorbar(severity_image, ax=severity_axis, label="Combined severity")
    severity_axis.set_title("Complete measured THz severity")

    mask = (surface > threshold).astype(float)
    mask_axis.pcolormesh(
        xx,
        yy,
        mask,
        shading="auto",
        cmap=ListedColormap(["#d9d9d9", "#d73027"]),
        vmin=0.0,
        vmax=1.0,
    )
    draw_manual_overlay(mask_axis, manual_label, bounds)
    mask_axis.set_title(f"THz rule mask: severity > {threshold:g}")

    for axis in (severity_axis, mask_axis):
        axis.set_xlim(bounds[0], bounds[1])
        axis.set_ylim(bounds[2], bounds[3])
        axis.set_aspect("equal", adjustable="box")
        axis.set_xlabel("Stage x (mm)")
        axis.set_ylabel("Stage y (mm)")

    draw_manual_panel(
        manual_axis,
        manual_label,
        descriptor["label"],
        row,
        descriptor,
    )

    figure.suptitle(
        f"{dataset['scan_id']} | manual label is not a pixel-level ground-truth mask",
        fontsize=13,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=140, bbox_inches="tight")
    plt.close(figure)
    return output_path


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0]) if rows else []
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def plot_overview(rows, output_path, threshold):
    manual_labels = [row["manual_label"] for row in rows]
    predicted_labels = [row["severity_label"] for row in rows]
    confusion = np.zeros((len(LABEL_ORDER), len(LABEL_ORDER)), dtype=int)
    lookup = {label: index for index, label in enumerate(LABEL_ORDER)}
    for manual, predicted in zip(manual_labels, predicted_labels):
        confusion[lookup[manual], lookup[predicted]] += 1

    figure, axes = plt.subplots(2, 2, figsize=(14, 11), constrained_layout=True)
    matrix_axis, count_axis, fraction_axis, text_axis = axes.ravel()

    image = matrix_axis.imshow(confusion, cmap="Blues")
    figure.colorbar(image, ax=matrix_axis, label="Scans")
    ticks = np.arange(len(LABEL_ORDER))
    labels = [LABEL_ABBREVIATIONS[label] for label in LABEL_ORDER]
    matrix_axis.set_xticks(ticks, labels, rotation=45, ha="right")
    matrix_axis.set_yticks(ticks, labels)
    matrix_axis.set_xlabel("Severity-rule label")
    matrix_axis.set_ylabel("Manual label")
    matrix_axis.set_title("11-class comparison")
    for row_index in range(len(LABEL_ORDER)):
        for column_index in range(len(LABEL_ORDER)):
            value = confusion[row_index, column_index]
            if value:
                matrix_axis.text(
                    column_index,
                    row_index,
                    str(value),
                    ha="center",
                    va="center",
                    fontsize=8,
                    color="white" if value > confusion.max() / 2 else "black",
                )

    manual_counts = Counter(manual_labels)
    predicted_counts = Counter(predicted_labels)
    positions = np.arange(len(LABEL_ORDER))
    width = 0.4
    count_axis.bar(
        positions - width / 2,
        [manual_counts[label] for label in LABEL_ORDER],
        width,
        label="Manual",
    )
    count_axis.bar(
        positions + width / 2,
        [predicted_counts[label] for label in LABEL_ORDER],
        width,
        label="Severity rule",
    )
    count_axis.set_xticks(positions, labels, rotation=45, ha="right")
    count_axis.set_ylabel("Scans")
    count_axis.set_title("Label distributions")
    count_axis.legend()

    grouped = []
    grouped_names = []
    for label in LABEL_ORDER:
        values = [
            float(row["severity_gap_fraction"])
            for row in rows
            if row["manual_label"] == label
        ]
        if values:
            grouped.append(values)
            grouped_names.append(LABEL_ABBREVIATIONS[label])
    fraction_axis.boxplot(grouped, labels=grouped_names, showfliers=False)
    fraction_axis.axhline(0.01, color="0.4", linestyle="--", linewidth=1.0)
    fraction_axis.axhline(0.35, color="0.4", linestyle=":", linewidth=1.0)
    fraction_axis.set_ylabel(f"Fraction with severity > {threshold:g}")
    fraction_axis.set_title("THz rule response by manual label")
    fraction_axis.tick_params(axis="x", rotation=45)

    exact = np.mean([row["exact_11class_match"] == "1" for row in rows])
    binary = np.mean([row["binary_gap_match"] == "1" for row in rows])
    photo_count = sum(row["photo_path"] != "" for row in rows)
    scar_count = sum(row["manual_artifact_type"] == "scar" for row in rows)
    severity_gap_count = sum(
        row["severity_label"] != "good_contact" for row in rows
    )
    text_axis.axis("off")
    text_axis.text(
        0.0,
        1.0,
        (
            f"Manual scans: {len(rows)}\n"
            f"Matched endoscope images: {photo_count}\n"
            f"Exact 11-class agreement: {exact:.1%}\n"
            f"Binary gap/no-gap agreement: {binary:.1%}\n"
            f"Severity-rule gap calls: {severity_gap_count}/{len(rows)}\n"
            f"Manual scar artifacts: {scar_count}\n\n"
            "Important limitations\n"
            "- Manual labels are scan-level/action-oriented classes.\n"
            "- Manually reviewed scans were selected non-randomly.\n"
            "- No manually traced pixel-level air-gap masks exist.\n"
            "- Endoscope images are not registered to stage coordinates.\n"
            "- The THz mask is derived from the same severity threshold,\n"
            "  so it is not an independent ground truth."
        ),
        ha="left",
        va="top",
        fontsize=11,
    )
    figure.suptitle("Hospital THz severity versus manual review", fontsize=15)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(figure)


def write_report(path, rows, threshold, min_fraction, global_fraction):
    exact = np.mean([row["exact_11class_match"] == "1" for row in rows])
    binary = np.mean([row["binary_gap_match"] == "1" for row in rows])
    photo_count = sum(row["photo_path"] != "" for row in rows)
    scar_count = sum(row["manual_artifact_type"] == "scar" for row in rows)
    severity_gap_count = sum(
        row["severity_label"] != "good_contact" for row in rows
    )
    text = f"""# Severity Versus Manual Hospital Review

## Summary

- Manually reviewed control/ROI scans: `{len(rows)}`
- Matched region-specific endoscope images: `{photo_count}`
- Exact 11-class severity/manual agreement: `{exact:.1%}`
- Binary gap/no-gap severity/manual agreement: `{binary:.1%}`
- Severity-rule gap calls: `{severity_gap_count}/{len(rows)}`
- Manual scar-artifact cases: `{scar_count}`

The severity rule uses `combined_severity > {threshold:g}`. A scan is labelled
good contact below area fraction `{min_fraction:g}`, global gap at or above
`{global_fraction:g}`, and otherwise by the 3x3 cell containing the
severity-excess-weighted centroid.

## Ground-Truth Limitation

These figures do **not** compare against pixel-level air-gap ground truth.
The manual review provides one scan-level class (`good_contact`, `global_gap`,
or one 3x3 location). Some small, scar-related, dry-skin, or non-correctable
contact defects were intentionally labelled as good contact for the robot
action objective. The endoscope images are visual evidence but are not
registered to THz stage coordinates.

The 83 manually reviewed scans were selected non-randomly, primarily from
cases requiring review. The agreement percentages therefore diagnose target
mismatch in this reviewed subset; they are not unbiased estimates of hospital
cohort accuracy.

The thresholded THz mask is a deterministic view of the severity target and
must not be treated as independent validation. Proper kernel training should
use patient-level splits, and proper physical validation still requires
registered manual masks or controlled gap geometry.

## Outputs

- `severity_manual_agreement.csv`: per-scan labels and agreement indicators
- `severity_manual_overview.png`: aggregate confusion and distributions
- `figures/`: one severity/manual/photo comparison per scan
"""
    Path(path).write_text(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", default=str(DEFAULT_LABELS))
    parser.add_argument("--severity-dir", default=str(DEFAULT_SEVERITY_DIR))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--threshold", type=float, default=2.0)
    parser.add_argument("--min-gap-fraction", type=float, default=0.01)
    parser.add_argument("--global-gap-fraction", type=float, default=0.35)
    parser.add_argument("--max-scans", type=int)
    args = parser.parse_args()

    rows = load_manual_rows(args.labels)
    if args.max_scans is not None:
        rows = rows[: max(0, args.max_scans)]
    severity_dir = Path(args.severity_dir)
    output_dir = Path(args.output_dir)
    figure_dir = output_dir / "figures"
    output_rows = []

    for index, row in enumerate(rows, start=1):
        scan_id = row["scan_id"]
        severity_path = severity_dir / f"{scan_id}_severity.npz"
        if not severity_path.exists():
            raise FileNotFoundError(severity_path)
        dataset = load_severity_dataset(severity_path)
        descriptor = severity_descriptor(
            dataset["coords"],
            dataset["severity"],
            args.threshold,
            args.min_gap_fraction,
            args.global_gap_fraction,
        )
        photo_path = find_endoscope_photo(row)
        figure_path = figure_dir / f"{scan_id}.png"
        plot_comparison(
            dataset,
            row,
            photo_path,
            descriptor,
            args.threshold,
            figure_path,
        )
        manual_label = row["final_label_11class"]
        manual_gap = manual_label != "good_contact"
        severity_gap = descriptor["label"] != "good_contact"
        centroid = descriptor["centroid"]
        output_rows.append(
            {
                "scan_id": scan_id,
                "patient_id": row["patient_id"],
                "date_folder": row["date_folder"],
                "region_type": row["region_type"],
                "manual_label": manual_label,
                "severity_label": descriptor["label"],
                "exact_11class_match": str(
                    int(manual_label == descriptor["label"])
                ),
                "binary_gap_match": str(int(manual_gap == severity_gap)),
                "severity_gap_fraction": f"{descriptor['gap_fraction']:.8f}",
                "severity_gap_point_count": str(descriptor["gap_point_count"]),
                "severity_centroid_x_mm": ""
                if centroid is None
                else f"{float(centroid[0]):.8f}",
                "severity_centroid_y_mm": ""
                if centroid is None
                else f"{float(centroid[1]):.8f}",
                "manual_label_original": row.get("manual_label_original", ""),
                "manual_artifact_type": row.get("manual_artifact_type", ""),
                "robot_action_note": row.get("robot_action_note", ""),
                "severity_path": str(severity_path.resolve()),
                "photo_path": "" if photo_path is None else str(photo_path.resolve()),
                "figure_path": str(figure_path.resolve()),
            }
        )
        if index % 10 == 0 or index == len(rows):
            print(f"[{index}/{len(rows)}] comparison figures generated")

    write_csv(output_dir / "severity_manual_agreement.csv", output_rows)
    plot_overview(
        output_rows,
        output_dir / "severity_manual_overview.png",
        args.threshold,
    )
    write_report(
        output_dir / "README.md",
        output_rows,
        args.threshold,
        args.min_gap_fraction,
        args.global_gap_fraction,
    )
    print(f"Saved severity/manual comparison: {output_dir.resolve()}")


if __name__ == "__main__":
    main()
