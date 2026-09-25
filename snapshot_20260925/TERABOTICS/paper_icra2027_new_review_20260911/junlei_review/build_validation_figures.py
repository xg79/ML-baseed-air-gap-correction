"""Validate author-supplied summaries, derive statistics and draw vector figures.

Run from any directory: python analysis/build_validation_figures.py
Requires numpy and matplotlib. No robot interfaces or raw acquisition writes.
"""
from pathlib import Path
import json
import math
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path("/home/xg/Documents/TERABOTICS/paper_icra2027_new_overleaf")
SOURCE = Path(__file__).with_name("validation_20260911.json")
FIGURES = ROOT / "figures"
BLUE = "#24649C"
ORANGE = "#D97928"
GREEN = "#3E8777"
GRAY = "#63717B"
COLORS = [BLUE, ORANGE, GREEN, "#8262A8"]


def describe(values):
    a = np.asarray(values, dtype=float)
    return dict(n=len(a), mean=float(a.mean()), sample_sd=float(a.std(ddof=1)),
                median=float(np.median(a)), min=float(a.min()), max=float(a.max()))


def validate_and_summarize(data):
    b, h, cal = data["bed"], data["human"], data["calibration"]
    k = cal["duration_s"] / cal["travel_mm"]
    full = cal["gp_full_travel_mm"]
    assert b["initial_good_contact"] + b["corrected_contacts"] == b["trials"]
    assert len(b["final_gap_percent"]) == len(b["centroid_offset_mm"]) == b["corrected_contacts"]
    assert all(0 <= x < 5 for x in b["final_gap_percent"])
    assert all(0 < x < full for x in b["early_stop_travel_mm"])
    assert len(b["early_stop_travel_mm"]) + b["full_route_scans"] == b["trials"]
    assert h["volunteers"] * h["trials_per_volunteer"] == h["trials"]
    assert h["early_stop_scans"] + h["full_route_scans"] == h["trials"]
    assert h["initial_good_contact"] + h["corrected_contacts"] == h["trials"]
    for cohort in (b, h):
        assert cohort["force_prior_used"] + cohort["thz_only"] == cohort["trials"]
    for volunteer in h["by_volunteer"]:
        assert len(volunteer["centroid_offset_mm"]) == len(volunteer["initial_gap_percent"])
        assert len(volunteer["final_gap_percent"]) == len(volunteer["initial_gap_percent"])
    human_offsets = [x for v in h["by_volunteer"] for x in v["centroid_offset_mm"]]
    human_before = [x for v in h["by_volunteer"] for x in v["initial_gap_percent"]]
    human_after = [x for v in h["by_volunteer"] for x in v["final_gap_percent"]]
    assert all(0 <= x <= 100 for x in human_after)
    assert sum(x < 5 for x in human_after) == h["final_good_contact_among_corrected"]
    assert all(after < before for before, after in zip(human_before, human_after))
    assert len(human_offsets) == h["corrected_contacts"]
    bed_travel = b["early_stop_travel_mm"] + [full] * b["full_route_scans"]
    human_mean = (h["early_stop_scans"] * h["early_stop_mean_travel_mm"]
                  + h["full_route_scans"] * full) / h["trials"]
    result = {
        "source_status": data["provenance"]["status"],
        "seconds_per_mm": k,
        "bed_offset": describe(b["centroid_offset_mm"]),
        "human_offset": describe(human_offsets),
        "bed_final_gap_percent": describe(b["final_gap_percent"]),
        "bed_zero_final_gap_count": b["final_gap_percent"].count(0),
        "human_initial_gap_percent": describe(human_before),
        "human_final_gap_percent": describe(human_after),
        "human_zero_final_gap_count": human_after.count(0),
        "human_final_below_5_count": sum(x < 5 for x in human_after),
        "human_final_below_5_percent": 100 * sum(x < 5 for x in human_after) / len(human_after),
        "human_executed_rotations": len(h["one_round_final_gap_percent"]) + sum(
            len(s["gap_percent"]) - 1 for s in h["highlighted_sequences"]),
        "human_mean_reduction_percentage_points": float(np.mean(human_before) - np.mean(human_after)),
        "bed_early_stop_percent": 100 * len(b["early_stop_travel_mm"]) / b["trials"],
        "human_early_stop_percent": 100 * h["early_stop_scans"] / h["trials"],
        "bed_all_travel": describe(bed_travel),
        "bed_early_travel": describe(b["early_stop_travel_mm"]),
        "human_all_mean_travel_mm": human_mean,
        "human_early_mean_travel_mm": h["early_stop_mean_travel_mm"],
        "times_s": {
            "square_estimate": cal["square_travel_mm"] * k,
            "full_gp_route_estimate": full * k,
            "bed_all_estimate": np.mean(bed_travel) * k,
            "bed_early_estimate": np.mean(b["early_stop_travel_mm"]) * k,
            "human_all_estimate": human_mean * k,
            "human_early_estimate": h["early_stop_mean_travel_mm"] * k,
            "dense_measured_mean": cal["dense_measured_mean_s"],
        },
    }
    for name, distance in (("bed", np.mean(bed_travel)), ("human", human_mean)):
        result[name + "_reduction_percent"] = {
            "vs_full_gp_route": 100 * (1 - distance / full),
            "vs_square": 100 * (1 - distance / cal["square_travel_mm"]),
            "estimated_time_vs_measured_dense_mean":
                100 * (1 - distance * k / cal["dense_measured_mean_s"]),
        }
    # Individual human early-stop lengths and XY centroid vectors were not supplied.
    assert math.isclose(result["bed_all_travel"]["mean"], 67)
    assert math.isclose(human_mean, 61 + 2 / 3)
    return result


def style(ax, axis="y"):
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(length=3, width=.6)
    ax.grid(axis=axis, color="#D6DDE2", lw=.45, zorder=0)
    ax.set_axisbelow(True)


def spread_dots(values, row, step=.072, bin_width=.14):
    """Deterministic categorical dot packing; only the x value is quantitative."""
    bins = {}
    points = []
    for value in sorted(values):
        group = round(value / bin_width)
        bins.setdefault(group, []).append(value)
    for group in bins.values():
        offsets = (np.arange(len(group)) - (len(group) - 1) / 2) * step
        points.extend((v, row + float(o)) for v, o in zip(group, offsets))
    return np.asarray(points)


def accuracy_figure(data, stats):
    b, h = data["bed"], data["human"]
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.35),
                             gridspec_kw={"width_ratios": [1.18, 1, 1.06]})
    fig.subplots_adjust(left=.080, right=.985, bottom=.22, top=.82, wspace=.50)
    ax = axes[0]
    series = [b["centroid_offset_mm"]] + [v["centroid_offset_mm"] for v in h["by_volunteer"]]
    for row, (values, color) in enumerate(zip(series, COLORS)):
        dots = spread_dots(values, row)
        ax.scatter(dots[:, 0], dots[:, 1], s=22, color=color,
                   edgecolors="white", linewidths=.45, zorder=3)
        ax.plot([np.mean(values)] * 2, [row - .21, row + .21], color="#202D36", lw=1.5, zorder=4)
    ax.set(yticks=range(4), yticklabels=["Planar (17)", "V1 (4)", "V2 (3)", "V3 (4)"],
           xlim=(0, 3.7), ylim=(3.48, -.48), xticks=[0, 1, 2, 3],
           xlabel="Centroid offset (mm)")
    ax.set_title("(a) GP vs. dense scan", loc="left", pad=17, weight="semibold")
    ax.text(0, 1.02, "Dots: contacts   |: group mean", transform=ax.transAxes,
            fontsize=6.8, color=GRAY)
    style(ax, "x")

    ax = axes[1]
    ax.axhspan(0, 5, color="#EAF2F8", zorder=-1)
    ax.axhline(5, color=BLUE, ls=(0, (3, 2)), lw=.8)
    ax.text(1, 5.13, "Good contact: <5%", fontsize=6.8, color=BLUE)
    x = np.arange(1, len(b["final_gap_percent"]) + 1)
    ax.vlines(x, 0, b["final_gap_percent"], color=BLUE, lw=.9)
    ax.scatter(x, b["final_gap_percent"], s=20, color=BLUE,
               edgecolors="white", linewidths=.4, zorder=3)
    ax.set(xlim=(.25, 17.75), ylim=(-.45, 5.8), xticks=[1, 5, 9, 13, 17],
           yticks=[0, 2, 4], xlabel="Corrected contact", ylabel="Final gap fraction (%)")
    ax.set_title("(b) Planar: after correction", loc="left", pad=17, weight="semibold")
    ax.text(0, 1.02, "17/17 good contact", transform=ax.transAxes,
            fontsize=6.8, color=GRAY)
    style(ax)

    ax = axes[2]
    ax.axhspan(0, 5, color="#EAF2F8", zorder=-1)
    ax.axhline(5, color=BLUE, ls=(0, (3, 2)), lw=.8)
    for before, after in zip(h["one_round_initial_gap_percent"], h["one_round_final_gap_percent"]):
        ax.plot([0, 1], [before, after], color="#AEB8C0", lw=.7,
                marker="o", ms=2.5, alpha=.9, zorder=2)
    for example, color, marker in zip(h["highlighted_sequences"], [ORANGE, COLORS[3]], ["o", "s"]):
        values = example["gap_percent"]
        if example["final_decision"] == "hold":
            # Retain the complete-cohort trajectory, without a case callout.
            # The reason for the terminal decision is discussed in the text.
            ax.plot(range(len(values)), values, color="#AEB8C0", lw=.7,
                    marker="o", ms=2.5, alpha=.9, zorder=2)
            continue
        ax.plot(range(len(values)), values, marker=marker, ms=4.5, color=color, lw=1.35,
                zorder=3)
        for i, value in enumerate(values):
            dy = 6
            dx = 4 if i == 2 else 0
            ax.annotate(f"{value}%", (i, value), xytext=(dx, dy),
                        textcoords="offset points", ha="left" if i == 2 else "center",
                        va="center", color=color, fontsize=6.8)
    ax.set(xlim=(-.2, 2.47), ylim=(-5, 51), xticks=[0, 1, 2],
           xticklabels=["Before", "First", "Second"], yticks=[0, 20, 40],
           xlabel="Correction", ylabel="Gap fraction (%)")
    ax.set_title("(c) Human: correction", loc="left", pad=17, weight="semibold")
    ax.text(0, 1.02, "10/11 good contact", transform=ax.transAxes,
            fontsize=6.8, color=GRAY)
    style(ax)
    save(fig, "validation_results")


def travel_figure(data, stats):
    """Travel is plotted directly; modelled times remain explicitly in the table."""
    cal, b, h = data["calibration"], data["bed"], data["human"]
    values = [cal["gp_full_travel_mm"], cal["square_travel_mm"],
              stats["bed_all_travel"]["mean"], stats["human_all_mean_travel_mm"]]
    labels = ["Complete sparse", "Square, no GP", "GP: planar (25)", "GP: human (18)"]
    fig, ax = plt.subplots(figsize=(3.42, 1.85))
    fig.subplots_adjust(left=.34, right=.94, bottom=.28, top=.94)
    ax.barh(range(4), values, height=.56,
            color=["#B0BBC4", "#D1D9DE", BLUE, ORANGE], zorder=2)
    for row, value in enumerate(values):
        ax.text(value + 1.1, row, f"{value:.1f}", va="center", fontsize=7)
    ax.set(yticks=range(4), yticklabels=labels, ylim=(3.6, -.6), xlim=(0, 92),
           xticks=[0, 20, 40, 60, 80], xlabel="Mean stage travel (mm)")
    style(ax, "x")
    save(fig, "validation_travel")


def save(fig, name):
    fig.savefig(FIGURES / f"{name}.pdf", bbox_inches="tight", pad_inches=.045)
    fig.savefig(FIGURES / f"{name}.png", dpi=220, bbox_inches="tight", pad_inches=.045)
    plt.close(fig)


def main():
    data = json.loads(SOURCE.read_text())
    stats = validate_and_summarize(data)
    Path(__file__).with_name("validation_20260911_metrics.json").write_text(
        json.dumps(stats, indent=2) + "\n")
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7.7,
                         "axes.titlesize": 8.0, "axes.labelsize": 7.5,
                         "xtick.labelsize": 7, "ytick.labelsize": 7,
                         "pdf.fonttype": 42, "ps.fonttype": 42})
    accuracy_figure(data, stats)
    travel_figure(data, stats)
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
