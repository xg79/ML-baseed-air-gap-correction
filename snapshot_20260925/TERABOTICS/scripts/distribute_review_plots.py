import argparse
import csv
import shutil
from collections import defaultdict
from pathlib import Path


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fieldnames):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def truthy(value):
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def safe_label(value):
    return str(value).replace("/", "_").replace(" ", "_")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default="analysis/hospital_data/hospital_pseudolabels_grid11.csv")
    parser.add_argument("--fallback-csv", default="analysis/hospital_data/hospital_pseudolabels.csv")
    parser.add_argument("--plot-dir", default="analysis/hospital_data/manual_review_plots")
    parser.add_argument("--folder-name", default="_airgap_review")
    parser.add_argument("--index", default="analysis/hospital_data/folder_review_index.csv")
    parser.add_argument("--only-pseudo-labeled", action="store_true", default=True)
    args = parser.parse_args()

    csv_path = Path(args.csv)
    if not csv_path.exists():
        csv_path = Path(args.fallback_csv)

    rows = read_csv(csv_path)
    plot_dir = Path(args.plot_dir)
    per_folder = defaultdict(list)
    copied = 0
    missing = 0

    for row in rows:
        if args.only_pseudo_labeled and row.get("label_status") != "pseudo_labeled":
            continue

        plot_path = plot_dir / f"{row['scan_id']}.png"
        raw_path = Path(row["raw_file_path"])
        review_dir = raw_path.parent / args.folder_name
        review_dir.mkdir(parents=True, exist_ok=True)

        review_tag = "REVIEW" if truthy(row.get("needs_manual_review")) else "OK"
        label = safe_label(row.get("label_11class") or row.get("pseudo_label"))
        out_name = f"{raw_path.stem}__{label}__{review_tag}.png"
        out_path = review_dir / out_name

        local_row = dict(row)
        local_row["local_review_plot"] = str(out_path)
        local_row["central_review_plot"] = str(plot_path)

        if plot_path.exists():
            shutil.copy2(plot_path, out_path)
            copied += 1
        else:
            local_row["review_plot_missing"] = "true"
            missing += 1

        per_folder[review_dir].append(local_row)

    index_rows = []
    for review_dir, folder_rows in sorted(per_folder.items(), key=lambda item: str(item[0])):
        fieldnames = list(folder_rows[0].keys())
        write_csv(review_dir / "airgap_review_all.csv", folder_rows, fieldnames)
        todo_rows = [row for row in folder_rows if truthy(row.get("needs_manual_review"))]
        write_csv(review_dir / "airgap_review_todo.csv", todo_rows, fieldnames)

        readme = review_dir / "README_AIRGAP_REVIEW.txt"
        readme.write_text(
            "Air-gap review sidecar folder.\n\n"
            "Open the PNG files alongside the original THz npz files and endoscope images.\n"
            "Files ending in __REVIEW.png need manual checking.\n"
            "Files ending in __OK.png were accepted by the current rule as lower-risk pseudo-labels.\n\n"
            "excised_ROI scans are kept for reference only and are excluded from training / first-pass review.\n\n"
            "Edit the central manual label file when checking labels:\n"
            "analysis/hospital_data/hospital_manual_labels_grid11.csv\n",
            encoding="utf-8",
        )

        index_rows.append(
            {
                "review_folder": str(review_dir),
                "source_folder": str(review_dir.parent),
                "num_plots": len(folder_rows),
                "num_needs_review": len(todo_rows),
                "todo_csv": str(review_dir / "airgap_review_todo.csv"),
                "all_csv": str(review_dir / "airgap_review_all.csv"),
            }
        )

    write_csv(args.index, index_rows, list(index_rows[0].keys()) if index_rows else [])
    print(f"copied plots: {copied}")
    print(f"missing plots: {missing}")
    print(f"review folders: {len(index_rows)}")
    print(f"wrote {args.index}")


if __name__ == "__main__":
    main()
