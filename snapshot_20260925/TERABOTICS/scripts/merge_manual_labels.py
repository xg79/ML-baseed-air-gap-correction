import argparse
from pathlib import Path

from hospital_airgap_utils import CLASS_NAMES, read_csv, truthy, write_csv


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pseudo", default="analysis/hospital_data/hospital_pseudolabels.csv")
    parser.add_argument("--manual", default="analysis/hospital_data/hospital_manual_labels.csv")
    parser.add_argument("--output", default="analysis/hospital_data/hospital_final_labels.csv")
    args = parser.parse_args()

    rows = read_csv(args.manual if Path(args.manual).exists() else args.pseudo)
    output_rows = []
    for row in rows:
        manual_label = row.get("manual_label", "").strip()
        pseudo_label = row.get("pseudo_label", "").strip()
        if manual_label:
            final_label = manual_label
            source = "manual"
        elif pseudo_label and not truthy(row.get("needs_manual_review", "")):
            final_label = pseudo_label
            source = "pseudo"
        else:
            final_label = ""
            source = "unresolved"

        row["final_label"] = final_label
        row["final_label_source"] = source
        row["final_label_valid"] = str(final_label in CLASS_NAMES).lower() if final_label else "false"
        output_rows.append(row)

    fieldnames = list(output_rows[0].keys()) if output_rows else []
    write_csv(args.output, output_rows, fieldnames)
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()

