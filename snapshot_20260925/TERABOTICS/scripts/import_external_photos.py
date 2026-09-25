import argparse
import csv
import os
import re
import shutil
from collections import defaultdict
from pathlib import Path


IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".heic",
    ".tif",
    ".tiff",
    ".bmp",
    ".gif",
}


def write_csv(path, rows, fieldnames):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def patient_id_from_parts(parts):
    return next((part for part in parts if re.fullmatch(r"T\d+", part)), "")


def safe_relative_after_anchor(parts, date_folder, patient_id):
    if patient_id:
        anchor_index = parts.index(patient_id)
    else:
        anchor_index = 0
    return Path(*parts[anchor_index + 1 :])


def unique_destination(path):
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    counter = 2
    while True:
        candidate = parent / f"{stem}__{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def same_file_content_enough(src, dst):
    if not dst.exists():
        return False
    return src.stat().st_size == dst.stat().st_size


def link_or_copy(src, dst, mode):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if same_file_content_enough(src, dst):
        return "exists", dst
    dst = unique_destination(dst)
    if mode == "copy":
        shutil.copy2(src, dst)
        return "copied", dst
    if mode == "symlink":
        os.symlink(src, dst)
        return "symlinked", dst

    try:
        os.link(src, dst)
        return "hardlinked", dst
    except OSError:
        shutil.copy2(src, dst)
        return "copied_fallback", dst


def discover_images(photo_root):
    return sorted(
        path
        for path in Path(photo_root).rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def map_photo_to_target(src, photo_root, workspace_root):
    rel = src.relative_to(photo_root)
    parts = rel.parts
    if not parts:
        return None, "empty_relative_path", "", "", ""

    date_folder = parts[0]
    patient_id = patient_id_from_parts(parts)
    if patient_id:
        target_base = workspace_root / date_folder / patient_id
    else:
        target_base = workspace_root / date_folder

    if not target_base.exists():
        return None, "target_folder_missing", date_folder, patient_id, ""

    remaining = safe_relative_after_anchor(parts, date_folder, patient_id)
    if not remaining.parts:
        remaining = Path(src.name)

    target_dir = target_base / "_airgap_review" / "external_photos"
    target_path = target_dir / remaining
    return target_path, "matched", date_folder, patient_id, str(target_base)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--photo-root", default="/home/xg/Documents/TERABOTICS_inc_photos")
    parser.add_argument("--workspace-root", default=".")
    parser.add_argument("--mode", choices=["hardlink", "copy", "symlink"], default="hardlink")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--index", default="analysis/hospital_data/external_photo_import_index.csv")
    parser.add_argument("--unmatched", default="analysis/hospital_data/external_photo_unmatched.csv")
    args = parser.parse_args()

    photo_root = Path(args.photo_root).resolve()
    workspace_root = Path(args.workspace_root).resolve()
    images = discover_images(photo_root)

    rows = []
    unmatched_rows = []
    per_review_folder = defaultdict(list)
    counts = defaultdict(int)

    for src in images:
        target_path, match_status, date_folder, patient_id, target_base = map_photo_to_target(
            src, photo_root, workspace_root
        )
        row = {
            "source_path": str(src),
            "source_relative_path": str(src.relative_to(photo_root)),
            "date_folder": date_folder,
            "patient_id": patient_id,
            "target_base_folder": target_base,
            "target_path": str(target_path) if target_path else "",
            "match_status": match_status,
            "import_action": "dry_run" if args.dry_run and target_path else "",
            "file_size_bytes": src.stat().st_size,
        }

        if target_path is None:
            counts[match_status] += 1
            unmatched_rows.append(row)
            rows.append(row)
            continue

        if args.dry_run:
            counts["would_import"] += 1
        else:
            action, actual_target_path = link_or_copy(src, target_path, args.mode)
            row["import_action"] = action
            row["target_path"] = str(actual_target_path)
            counts[action] += 1

        rows.append(row)
        review_folder = Path(target_base) / "_airgap_review"
        per_review_folder[review_folder].append(row)

    write_csv(workspace_root / args.index, rows, list(rows[0].keys()) if rows else [])
    write_csv(workspace_root / args.unmatched, unmatched_rows, list(rows[0].keys()) if rows else [])

    if not args.dry_run:
        for review_folder, folder_rows in per_review_folder.items():
            external_dir = review_folder / "external_photos"
            readme = external_dir / "README_EXTERNAL_PHOTOS.txt"
            readme.parent.mkdir(parents=True, exist_ok=True)
            readme.write_text(
                "External camera and processed endoscope photos linked/copied from:\n"
                f"{photo_root}\n\n"
                "These files are sidecar review material for manual air-gap label checking.\n"
                "Raw THz data are not modified.\n",
                encoding="utf-8",
            )
            write_csv(
                external_dir / "external_photo_index.csv",
                folder_rows,
                list(folder_rows[0].keys()) if folder_rows else [],
            )

    print(f"photo_root: {photo_root}")
    print(f"workspace_root: {workspace_root}")
    print(f"images_found: {len(images)}")
    for key in sorted(counts):
        print(f"{key}: {counts[key]}")
    print(f"wrote {workspace_root / args.index}")
    print(f"wrote {workspace_root / args.unmatched}")


if __name__ == "__main__":
    main()
