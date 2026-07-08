import argparse
import csv
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from zipfile import ZipFile


XLSX_NS = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

ALLOWED_GRID11 = {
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
    "uncertain",
}

MANUAL_LABEL_MAP = {
    "good_contact": ("good_contact", ""),
    "good_contact_scar": ("good_contact", "scar"),
    "global_air": ("global_gap", ""),
    "global_gap": ("global_gap", ""),
    "bottom_left": ("bottom_left_gap", ""),
    "bottom_center": ("bottom_center_gap", ""),
    "bottom_right": ("bottom_right_gap", ""),
    "middle_left": ("middle_left_gap", ""),
    "middle_center": ("middle_center_gap", ""),
    "middle_right": ("middle_right_gap", ""),
    "top_left": ("top_left_gap", ""),
    "top_center": ("top_center_gap", ""),
    "top_right": ("top_right_gap", ""),
    "left_gap": ("middle_left_gap", ""),
    "right_gap": ("middle_right_gap", ""),
    "top_gap": ("top_center_gap", ""),
    "bottom_gap": ("bottom_center_gap", ""),
    "uncertain": ("uncertain", ""),
}


def truthy(value):
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def col_to_idx(cell_ref):
    match = re.match(r"([A-Z]+)", cell_ref)
    if not match:
        return 0
    col = match.group(1)
    idx = 0
    for char in col:
        idx = idx * 26 + (ord(char) - ord("A") + 1)
    return idx - 1


def shared_string_text(si):
    return "".join(node.text or "" for node in si.findall(".//a:t", XLSX_NS))


def read_xlsx(path):
    with ZipFile(path) as zf:
        shared_strings = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared_strings = [shared_string_text(si) for si in root.findall("a:si", XLSX_NS)]

        sheet = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        sheet_rows = []
        for row in sheet.findall(".//a:sheetData/a:row", XLSX_NS):
            values = []
            for cell in row.findall("a:c", XLSX_NS):
                idx = col_to_idx(cell.attrib.get("r", "A1"))
                while len(values) <= idx:
                    values.append("")

                cell_type = cell.attrib.get("t")
                value_node = cell.find("a:v", XLSX_NS)
                if cell_type == "inlineStr":
                    inline = cell.find("a:is", XLSX_NS)
                    value = shared_string_text(inline) if inline is not None else ""
                elif value_node is None:
                    value = ""
                elif cell_type == "s":
                    value = shared_strings[int(value_node.text)]
                else:
                    value = value_node.text or ""
                values[idx] = value
            sheet_rows.append(values)

    if not sheet_rows:
        return [], []

    header = sheet_rows[0]
    rows = []
    for values in sheet_rows[1:]:
        values = values + [""] * (len(header) - len(values))
        rows.append(dict(zip(header, values[: len(header)])))
    return header, rows


def read_table(path):
    path = Path(path)
    if path.suffix.lower() == ".xlsx":
        return read_xlsx(path)
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames or [], list(reader)


def write_csv(path, rows, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def normalize_manual_label(raw_label):
    label = (raw_label or "").strip()
    if not label:
        return "", "", ""
    label_key = label.lower().replace(" ", "_")
    if label_key in MANUAL_LABEL_MAP:
        normalized, artifact = MANUAL_LABEL_MAP[label_key]
        return normalized, artifact, ""
    if label_key in ALLOWED_GRID11:
        return label_key, "", ""
    return "", "", f"unknown_manual_label:{label}"


def curate_rows(rows):
    curated = []
    for row in rows:
        row = dict(row)
        manual_raw = (row.get("manual_label_11class") or "").strip()
        if not manual_raw:
            manual_raw = (row.get("manual_label") or "").strip()

        normalized_manual, artifact_type, warning = normalize_manual_label(manual_raw)
        needs_review = truthy(row.get("needs_manual_review"))
        is_training_candidate = truthy(row.get("training_candidate"))

        final_label = ""
        final_source = "unresolved"
        if normalized_manual:
            final_label = normalized_manual
            final_source = "manual"
        elif is_training_candidate and not needs_review:
            final_label = (row.get("label_11class") or "").strip()
            final_source = "pseudo_ok"

        final_valid = final_label in ALLOWED_GRID11
        training_use = is_training_candidate and final_valid and final_label != "uncertain"

        robot_action_label = final_label
        robot_action_note = ""
        if manual_raw.lower().replace(" ", "_") == "good_contact_scar":
            robot_action_label = "good_contact"
            robot_action_note = "scar_artifact_not_rotation_correctable"

        row["manual_label_original"] = manual_raw
        row["manual_label_11class_normalized"] = normalized_manual
        row["manual_artifact_type"] = artifact_type
        row["manual_curation_warning"] = warning
        row["final_label_11class"] = final_label
        row["final_label_source"] = final_source
        row["final_label_valid"] = str(final_valid).lower()
        row["training_use"] = str(training_use).lower()
        row["robot_action_label"] = robot_action_label
        row["robot_action_note"] = robot_action_note
        curated.append(row)
    return curated


def print_summary(rows):
    print(f"rows: {len(rows)}")
    for key in [
        "manual_label_original",
        "manual_label_11class_normalized",
        "manual_artifact_type",
        "final_label_11class",
        "final_label_source",
        "training_use",
        "manual_curation_warning",
    ]:
        counter = Counter((row.get(key) or "").strip() for row in rows)
        print(f"\n{key}:")
        for label, count in counter.most_common(30):
            print(f"  {label or '<empty>'}: {count}")

    unresolved_training = [
        row
        for row in rows
        if truthy(row.get("training_candidate"))
        and truthy(row.get("needs_manual_review"))
        and not row.get("manual_label_11class_normalized")
    ]
    print(f"\nunresolved reviewed training candidates: {len(unresolved_training)}")
    for row in unresolved_training[:20]:
        print(f"  {row.get('scan_id')} {row.get('label_11class')} {row.get('relative_path')}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        default="analysis/hospital_data/hospital_manual_labels_grid11.csv.xlsx",
        help="Manual label table exported from Excel or CSV.",
    )
    parser.add_argument(
        "--parsed-output",
        default="analysis/hospital_data/hospital_manual_labels_grid11.from_excel.csv",
    )
    parser.add_argument(
        "--curated-output",
        default="analysis/hospital_data/hospital_final_labels_grid11_curated.csv",
    )
    parser.add_argument(
        "--training-output",
        default="analysis/hospital_data/hospital_training_labels_grid11_curated.csv",
    )
    parser.add_argument(
        "--unresolved-output",
        default="analysis/hospital_data/hospital_unresolved_training_review.csv",
    )
    args = parser.parse_args()

    header, rows = read_table(args.input)
    if not rows:
        raise SystemExit(f"No rows read from {args.input}")

    write_csv(args.parsed_output, rows, header)
    curated_rows = curate_rows(rows)
    curated_fieldnames = list(curated_rows[0].keys())
    write_csv(args.curated_output, curated_rows, curated_fieldnames)

    training_rows = [row for row in curated_rows if truthy(row.get("training_use"))]
    write_csv(args.training_output, training_rows, curated_fieldnames)

    unresolved_rows = [
        row
        for row in curated_rows
        if truthy(row.get("training_candidate"))
        and truthy(row.get("needs_manual_review"))
        and not row.get("manual_label_11class_normalized")
    ]
    write_csv(args.unresolved_output, unresolved_rows, curated_fieldnames)

    print(f"wrote {args.parsed_output}")
    print(f"wrote {args.curated_output}")
    print(f"wrote {args.training_output}")
    print(f"wrote {args.unresolved_output}")
    print_summary(curated_rows)


if __name__ == "__main__":
    main()
