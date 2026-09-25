#!/usr/bin/env python3
"""Build vector figures for the ICRA manuscript from copied experiment data."""

from __future__ import annotations

import json
import csv
import glob
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.path import Path as MplPath
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle
from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
OUT = ROOT / "figures"
OUT.mkdir(parents=True, exist_ok=True)

BLUE = "#2F6FB0"
ORANGE = "#E68632"
GRAY = "#707070"
LIGHT_BLUE = "#E8F1FA"
LIGHT_ORANGE = "#FBECDD"
LIGHT_GRAY = "#EEEEEE"


def add_box(ax, xy, wh, text, face, edge, fontsize=8.2):
    x, y = xy
    w, h = wh
    patch = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.005,rounding_size=0.012",
        linewidth=1.05, edgecolor=edge, facecolor=face,
    )
    ax.add_patch(patch)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
            fontsize=fontsize, color="#202020", linespacing=1.15)
    return patch


def add_arrow(ax, start, end, color="#555555", style="-|>"):
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle=style,
                                 mutation_scale=10, linewidth=1.25,
                                 color=color, shrinkA=2, shrinkB=2))


def patch_center(patch):
    """Return a center point suitable for patch-aware diagram connectors."""
    if isinstance(patch, FancyBboxPatch):
        return (
            patch.get_x() + patch.get_width() / 2,
            patch.get_y() + patch.get_height() / 2,
        )
    vertices = np.asarray(patch.get_xy(), dtype=float)
    return tuple(np.mean(vertices, axis=0))


def connect_patches(ax, source, target, color="#555555", rad=0.0):
    """Connect patch boundaries, leaving visible white space at both ends."""
    arrow = FancyArrowPatch(
        patch_center(source), patch_center(target),
        patchA=source, patchB=target,
        arrowstyle="-|>", mutation_scale=9.0,
        linewidth=1.05, color=color,
        shrinkA=4.0, shrinkB=4.0,
        connectionstyle=f"arc3,rad={rad}",
    )
    ax.add_patch(arrow)
    return arrow


def build_system_pipeline():
    # Draw at the final IEEE two-column width.  This avoids presentation-size
    # artwork being reduced until labels and arrow clearances become too small.
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["ps.fonttype"] = 42
    fig, ax = plt.subplots(figsize=(7.05, 2.80))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Existing PicoBot target-to-contact sequence.
    top_w, top_h = 0.19, 0.145
    top_x = [0.035, 0.282, 0.529, 0.776]
    y_top = 0.775
    top = [
        ("Select and track\nRGB target", LIGHT_BLUE, BLUE),
        ("Back-project depth +\ncrop local 3-D patch", LIGHT_BLUE, BLUE),
        ("Estimate local normal +\nsend target pose", LIGHT_BLUE, BLUE),
        ("Detect axial contact +\nregulate 0–5 N setpoint", LIGHT_GRAY, GRAY),
    ]
    top_patches = [
        add_box(ax, (x, y_top), (top_w, top_h), label, face, edge, fontsize=7.8)
        for x, (label, face, edge) in zip(top_x, top)
    ]
    for source, target in zip(top_patches[:-1], top_patches[1:]):
        connect_patches(ax, source, target)

    # THz-native loop is read right-to-left, creating a compact snake without
    # long arrows passing behind text.
    y_loop, loop_h = 0.278, 0.160
    scan = add_box(
        ax, (0.790, y_loop), (0.175, loop_h),
        "Acquire sparse\nTHz route prefix", LIGHT_ORANGE, ORANGE, fontsize=7.8,
    )
    field = add_box(
        ax, (0.585, y_loop), (0.160, loop_h),
        "Reconstruct\ncontact map +\nuncertainty", LIGHT_ORANGE, ORANGE,
        fontsize=7.3,
    )
    diamond_vertices = np.asarray([
        (0.505, y_loop + loop_h + 0.010),
        (0.565, y_loop + loop_h / 2),
        (0.505, y_loop - 0.010),
        (0.445, y_loop + loop_h / 2),
    ])
    decision = Polygon(
        diamond_vertices, closed=True, facecolor=LIGHT_ORANGE,
        edgecolor=ORANGE, linewidth=1.05,
    )
    ax.add_patch(decision)
    ax.text(0.505, y_loop + loop_h / 2, "Supported\nair gap?",
            ha="center", va="center", fontsize=7.4, color="#202020",
            linespacing=1.08)
    rotate = add_box(
        ax, (0.245, y_loop), (0.155, loop_h),
        "Retract 20 mm +\nbounded roll/pitch", LIGHT_ORANGE, ORANGE,
        fontsize=7.6,
    )
    recontact = add_box(
        ax, (0.035, y_loop), (0.165, loop_h),
        "Force recontact +\nTHz verification", LIGHT_ORANGE, ORANGE,
        fontsize=7.7,
    )
    hold = add_box(
        ax, (0.420, 0.535), (0.170, 0.105),
        "Contact adequate:\ncontinue THz sensing", LIGHT_GRAY, GRAY,
        fontsize=7.4,
    )

    connect_patches(ax, scan, field, ORANGE)
    connect_patches(ax, field, decision, ORANGE)
    connect_patches(ax, decision, rotate, ORANGE)
    connect_patches(ax, rotate, recontact, ORANGE)
    connect_patches(ax, decision, hold, GRAY)
    ax.text(0.417, y_loop + loop_h / 2 + 0.028, "yes", ha="center",
            fontsize=6.8, color=ORANGE)
    ax.text(0.526, 0.482, "no", ha="left", fontsize=6.8, color=GRAY)

    # Landing hands off vertically to the diagnostic THz prefix.
    handoff = MplPath(
        [
            (top_x[-1] + top_w / 2, y_top),
            (top_x[-1] + top_w / 2, y_loop + loop_h),
        ],
        [MplPath.MOVETO, MplPath.LINETO],
    )
    ax.add_patch(FancyArrowPatch(
        path=handoff, arrowstyle="-|>", mutation_scale=9,
        linewidth=1.05, color=ORANGE,
    ))

    # Verification returns to the sparse scan along an unobstructed baseline.
    feedback = MplPath(
        [
            (0.035 + 0.165 / 2, y_loop),
            (0.035 + 0.165 / 2, 0.105),
            (0.790 + 0.175 / 2, 0.105),
            (0.790 + 0.175 / 2, y_loop),
        ],
        [MplPath.MOVETO, MplPath.LINETO, MplPath.LINETO, MplPath.LINETO],
    )
    ax.add_patch(FancyArrowPatch(
        path=feedback, arrowstyle="-|>", mutation_scale=10,
        linewidth=1.0, color=ORANGE,
    ))

    ax.text(0.035, 0.955, "PicoBot target-to-contact sequence",
            fontsize=8.7, weight="bold", color=BLUE)
    ax.text(0.035, 0.685, "THz-native contact verification and correction",
            fontsize=8.7, weight="bold", color=ORANGE)
    ax.text(0.50, 0.047, "repeat verification only when correction is commanded",
            ha="center", fontsize=7.0, color="#555555")
    fig.subplots_adjust(left=0, right=1, bottom=0, top=1)
    fig.savefig(OUT / "system_pipeline.pdf")
    fig.savefig(OUT / "system_pipeline.png", dpi=240)
    plt.close(fig)


def sample_polyline(vertices, spacing=0.25):
    vertices = np.asarray(vertices, dtype=float)
    points = [vertices[0]]
    for start, end in zip(vertices[:-1], vertices[1:]):
        length = float(np.linalg.norm(end - start))
        count = max(1, int(np.ceil(length / spacing)))
        for fraction in np.linspace(0.0, 1.0, count + 1)[1:]:
            points.append(start + fraction * (end - start))
    points = np.asarray(points)
    distance = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    return points, distance


def rectangular_spiral_vertices(bounds, pitch):
    left, right, bottom, top = [float(value) for value in bounds]
    center = ((left + right) / 2.0, (bottom + top) / 2.0)
    vertices = [(left, top)]
    while right - left > 1e-9 and top - bottom > 1e-9:
        vertices.append((right, top))
        top -= pitch
        if top < bottom - 1e-9:
            break
        vertices.append((right, bottom))
        right -= pitch
        if right < left - 1e-9:
            break
        vertices.append((left, bottom))
        bottom += pitch
        if bottom > top + 1e-9:
            break
        vertices.append((left, top))
        left += pitch
    if np.linalg.norm(np.asarray(vertices[-1]) - center) > 1e-9:
        vertices.append(center)
    return np.asarray(vertices)


def route_vertices():
    xmin, xmax, ymin, ymax = -11.0, 11.0, -10.5, 10.5
    zigzag = []
    for index, y in enumerate(np.linspace(ymax, ymin, 12)):
        endpoints = [(xmin, y), (xmax, y)] if index % 2 == 0 else [(xmax, y), (xmin, y)]
        zigzag.extend(endpoints)

    selection_spiral = rectangular_spiral_vertices(
        (xmin, xmax, ymin, ymax), (ymax - ymin) / 11.0
    )
    # Exact 80-mm route used in the validation logs.  Unlike the dense
    # design-study spiral, it is inset 4 mm from the 22-mm prediction field.
    deployed_spiral = np.asarray([
        (-7.0, 7.0), (-7.0, -7.0), (7.0, -7.0), (7.0, 7.0),
        (-3.0, 7.0), (-3.0, -3.0), (3.0, -3.0), (3.0, 3.0),
        (3.0, 0.0), (0.0, 0.0),
    ])
    return np.asarray(zigzag), selection_spiral, deployed_spiral


def build_route_selection():
    routes = route_vertices()
    titles = [
        "(a) Zig-zag\n200-mm replay",
        "(b) Perimeter-first\n200-mm replay",
        "(c) Inset route\n80-mm deployment",
    ]
    colors = [BLUE, ORANGE, ORANGE]
    # Draw directly at IEEE single-column size so text is not later reduced
    # from a presentation-scale canvas.
    fig, axes = plt.subplots(1, 3, figsize=(3.45, 1.78), constrained_layout=True)
    for index, (ax, vertices, title, color) in enumerate(
        zip(axes, routes, titles, colors)
    ):
        points, distance = sample_polyline(vertices)
        prefix_distance = 200.0 if index < 2 else 80.0
        prefix = distance <= prefix_distance + 1e-9
        if index < 2:
            ax.axhspan(-10.5, -7.8, color="#F7CFA8", alpha=0.55, zorder=-2)
            ax.plot(points[:, 0], points[:, 1], color="#D0D0D0", lw=0.8)
            ax.text(-10.2, -9.4, "edge gap", fontsize=4.6, color="#8A4B18")
        else:
            ax.add_patch(Rectangle(
                (-11.0, -11.0), 22.0, 22.0, fill=False,
                edgecolor="#A5A5A5", linewidth=0.8, linestyle="--",
            ))
            ax.text(0.0, -10.2, "22-mm prediction field", ha="center",
                    fontsize=4.4, color="#666666")
        ax.plot(points[prefix, 0], points[prefix, 1], color=color, lw=1.0)
        ax.scatter(points[0, 0], points[0, 1], s=10, color="#222222", zorder=3)
        if index == 0:
            ax.text(0.0, -12.1, "81.0% / 1.82 mm",
                    ha="center", fontsize=5.3, color="#333333")
        elif index == 1:
            ax.text(0.0, -12.1, "86.5% / 1.55 mm",
                    ha="center", fontsize=5.3, color="#333333")
        else:
            ax.text(0.0, -12.1, "4-mm inset / pitch",
                    ha="center", fontsize=5.3, color="#333333")
        ax.set_title(title, fontsize=5.9, pad=1)
        ax.set_xlim(-11.8, 11.8); ax.set_ylim(-13.0, 11.3)
        ax.set_aspect("equal")
        ax.set_xticks([-10, 0, 10]); ax.set_yticks([-10, 0, 10])
        ax.tick_params(labelsize=4.7, length=1.5, pad=1)
        ax.set_xlabel("THz $x$ (mm)", fontsize=5.0, labelpad=1)
    axes[0].set_ylabel("THz $y$ (mm)", fontsize=5.0, labelpad=1)
    fig.savefig(OUT / "route_selection.pdf", bbox_inches="tight", pad_inches=0.03)
    fig.savefig(OUT / "route_selection.png", dpi=220,
                bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)


def load_map(path):
    z = np.load(path, allow_pickle=True)
    xy = z["query_coords"]
    ux = np.unique(xy[:, 0])
    uy = np.unique(xy[:, 1])
    state = z["predicted_decision_state"].reshape(len(uy), len(ux))
    route = z["coords"]
    shadow = json.loads(str(z["shadow_correction"].item()))
    return ux, uy, state, route, shadow


def draw_contact_map(ax, path, title, gap_fraction, show_direction=False):
    ux, uy, state, route, shadow = load_map(path)
    # Saved v3 encoding: 0=definite_good, 1=uncertain, 2=definite_air.
    cmap = ListedColormap(["#4C86C6", "#D6D6D6", "#F2A65A"])
    ax.imshow(state, origin="lower", extent=[ux.min(), ux.max(), uy.min(), uy.max()],
              cmap=cmap, vmin=0, vmax=2, interpolation="nearest", aspect="equal")
    ax.plot(route[:, 0], route[:, 1], color="#222222", lw=0.75, alpha=0.72)
    if show_direction and shadow.get("direction_thz_xy") is not None:
        d = np.asarray(shadow["direction_thz_xy"], dtype=float)
        ax.arrow(0, 0, 6.3 * d[0], 6.3 * d[1], width=0.18,
                 head_width=0.9, head_length=1.05, length_includes_head=True,
                 color="#111111", zorder=4)
    ax.set_title(f"{title}  ($a={gap_fraction:.3f}$)", fontsize=8.5, pad=2)
    ax.set_xlim(-11, 11)
    ax.set_ylim(-11, 11)
    ax.set_xticks([-10, 0, 10])
    ax.set_yticks([-10, 0, 10])
    ax.tick_params(labelsize=7, length=2)
    ax.set_xlabel("THz $x$ (mm)", fontsize=7.5)
    ax.set_ylabel("THz $y$ (mm)", fontsize=7.5)


def build_pre_post_examples():
    base = WORKSPACE / "xg2/xg"
    paths = [
        base / "airgap_validation/airgap_xy_validation_20260811_123340"
        / "trial_001_xm06p0_yp04p0_attempt_01/pre_correction/airgap_detection.npz",
        base / "airgap_validation/airgap_xy_validation_20260811_123340"
        / "trial_001_xm06p0_yp04p0_attempt_01/post_correction/airgap_detection.npz",
        base / "human_airgap_validation/human_airgap_validation_20260810_154314"
        / "trial_001_sshreeya_air_gap_forehead/pre_correction/airgap_detection.npz",
        base / "human_airgap_validation/human_airgap_validation_20260810_154314"
        / "trial_001_sshreeya_air_gap_forehead/post_correction_02/airgap_detection.npz",
    ]
    fractions = [0.3371647509578544, 0.0, 0.7814207650273224, 0.3908256880733945]
    titles = ["Surrogate: before", "Surrogate: after",
              "Human: before", "Human: after two rounds"]
    fig, axes = plt.subplots(1, 4, figsize=(10.6, 2.7), constrained_layout=True)
    for idx, (ax, path, title, frac) in enumerate(zip(axes, paths, titles, fractions)):
        draw_contact_map(ax, path, title, frac, show_direction=idx in (0, 2))
    fig.savefig(OUT / "pre_post_contact_maps.pdf", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(OUT / "pre_post_contact_maps.png", dpi=220,
                bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)


def load_cropped_photo(path, box):
    """Load an original photograph, apply EXIF orientation, and crop only."""
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        return np.asarray(image.crop(box))


def build_validation_photo_strip():
    """Conventional crops of the setup and two illustrative contact states."""
    photo_root = Path("/home/xg/Downloads/iCloud Photos")
    # The setup crop removes mostly ceiling/table margin but preserves the bed,
    # phantom, probe head, and robot.  Human crops emphasize the physical
    # interface and reduce unnecessary identifiable facial area.
    panels = [
        (
            photo_root / "IMG_2753.JPEG",
            (0, 210, 1536, 1917),
            "(a) Bed-surface setup",
        ),
        (
            photo_root / "IMG_2762.JPEG",
            (0, 35, 1680, 1280),
            "(b) Human: visible air gap",
        ),
        (
            photo_root / "IMG_2766.JPEG",
            (0, 35, 1680, 1280),
            "(c) Human: visually complete contact",
        ),
    ]
    fig, axes = plt.subplots(
        1, 3, figsize=(10.6, 2.72), constrained_layout=True,
        gridspec_kw={"width_ratios": [0.92, 1.36, 1.36]},
    )
    for index, (ax, (path, box, title)) in enumerate(zip(axes, panels)):
        ax.imshow(load_cropped_photo(path, box))
        ax.set_title(title, fontsize=8.3, pad=2)
        ax.set_xticks([]); ax.set_yticks([])
        if index == 1:
            ax.annotate(
                "gap", xy=(790, 650), xytext=(1120, 315),
                fontsize=7.2, weight="bold", color=ORANGE,
                arrowprops={"arrowstyle": "->", "color": ORANGE,
                            "lw": 1.35, "mutation_scale": 9},
            )
        elif index == 2:
            ax.annotate(
                "contact", xy=(790, 625), xytext=(1120, 315),
                fontsize=7.2, weight="bold", color=BLUE,
                arrowprops={"arrowstyle": "->", "color": BLUE,
                            "lw": 1.35, "mutation_scale": 9},
            )
        for spine in ax.spines.values():
            spine.set_color("#555555")
            spine.set_linewidth(0.8)
    fig.savefig(OUT / "validation_photo_strip.pdf",
                bbox_inches="tight", pad_inches=0.025)
    fig.savefig(OUT / "validation_photo_strip.png", dpi=220,
                bbox_inches="tight", pad_inches=0.025)
    plt.close(fig)


def draw_timestamp_matched_state(ax, path, title):
    """Draw the uncertainty-gated state paired to a timestamped photograph."""
    data = np.load(path, allow_pickle=True)
    query = data["query_coords"]
    ux = np.unique(query[:, 0])
    uy = np.unique(query[:, 1])
    state = data["predicted_decision_state"].reshape(len(uy), len(ux))
    route = data["route_vertices"]
    shadow = json.loads(str(data["shadow_correction"].item()))
    cmap = ListedColormap(["#4C86C6", "#D6D6D6", "#F2A65A"])
    norm = BoundaryNorm([-0.5, 0.5, 1.5, 2.5], cmap.N)
    image = ax.imshow(
        state, origin="lower",
        extent=[ux.min(), ux.max(), uy.min(), uy.max()],
        cmap=cmap, norm=norm, interpolation="nearest", aspect="equal",
    )
    ax.plot(route[:, 0], route[:, 1], color="#333333", lw=0.55, alpha=0.72)
    direction = shadow.get("direction_thz_xy")
    if direction is not None:
        direction = np.asarray(direction, dtype=float)
        ax.arrow(
            0, 0, 5.7 * direction[0], 5.7 * direction[1], width=0.15,
            head_width=0.8, head_length=0.9, length_includes_head=True,
            color="#111111", zorder=5,
        )
    gap_fraction = float(shadow["gap_area_fraction"])
    uncertainty_fraction = float(data["covered_uncertainty_fraction"])
    ax.set_title(
        f"{title}\n$a={gap_fraction:.3f},\\,u={uncertainty_fraction:.3f}$",
        fontsize=6.7, pad=1,
    )
    ax.set_xlim(-11, 11); ax.set_ylim(-11, 11)
    ax.set_xticks([-10, 0, 10]); ax.set_yticks([-10, 0, 10])
    ax.tick_params(labelsize=5.2, length=1.5, pad=1)
    ax.set_xlabel("THz $x$ (mm)", fontsize=5.6, labelpad=1)
    return image


def build_validation_evidence_strip():
    """Setup, representative photos, and one successful correction pair."""
    photo_root = Path("/home/xg/Downloads/iCloud Photos")
    setup = np.asarray(Image.open(OUT / "setup_background_removed.png").convert("RGB"))
    gap_photo = load_cropped_photo(
        photo_root / "IMG_2762.JPEG", (300, 190, 1380, 1170)
    )
    contact_photo = load_cropped_photo(
        photo_root / "IMG_2766.JPEG", (300, 190, 1380, 1170)
    )
    successful_trial = (
        WORKSPACE / "xg2/xg/human_airgap_validation"
        / "human_airgap_validation_20260810_152307"
        / "trial_001_Sshreeya_air_gap_face"
    )
    gap_npz = successful_trial / "pre_correction/airgap_detection.npz"
    contact_npz = successful_trial / "post_correction/airgap_detection.npz"

    fig, axes = plt.subplots(
        1, 5, figsize=(7.0, 1.92), constrained_layout=True,
        gridspec_kw={"width_ratios": [0.82, 1.16, 1.0, 1.16, 1.0]},
    )
    axes[0].imshow(setup)
    axes[0].set_title("(a) Bed-surface setup", fontsize=6.7, pad=1)
    axes[0].axis("off")

    for index, (ax, photo, title, label, color) in enumerate([
        (axes[1], gap_photo, "(b) Representative air gap", "gap", ORANGE),
        (axes[3], contact_photo, "(d) Representative contact", "contact", BLUE),
    ]):
        ax.imshow(photo)
        ax.set_title(title, fontsize=6.7, pad=1)
        ax.set_xticks([]); ax.set_yticks([])
        ax.annotate(
            label, xy=(485, 470), xytext=(700, 215),
            fontsize=6.2, weight="bold", color=color,
            arrowprops={"arrowstyle": "->", "color": color,
                        "lw": 1.05, "mutation_scale": 7},
        )
        for spine in ax.spines.values():
            spine.set_color("#555555"); spine.set_linewidth(0.65)

    draw_timestamp_matched_state(axes[2], gap_npz, "(c) Before correction")
    state_image = draw_timestamp_matched_state(
        axes[4], contact_npz, "(e) After correction"
    )
    cbar = fig.colorbar(
        state_image, ax=axes[4], fraction=0.075, pad=0.025,
        ticks=[0, 1, 2], boundaries=[-0.5, 0.5, 1.5, 2.5],
    )
    cbar.ax.set_yticklabels(["contact", "uncertain", "air gap"])
    cbar.ax.tick_params(labelsize=5.1)
    fig.savefig(OUT / "validation_evidence_strip.pdf", dpi=300,
                bbox_inches="tight", pad_inches=0.025)
    fig.savefig(OUT / "validation_evidence_strip.png", dpi=240,
                bbox_inches="tight", pad_inches=0.025)
    plt.close(fig)


def replay_frozen_hospital_case(map_path):
    """Run the unchanged bed-trained model on one historical hospital raster.

    This follows ``evaluate_predictive_loss_v3_hospital.py`` so the manuscript
    panel is regenerated from the frozen artifact rather than copied from a
    screenshot. Historical scans are dense rasters; the nominal deployed route
    is replayed by snapping its samples to stored waveforms within one THz spot
    radius. No hospital value is used to refit the model.
    """
    scripts = WORKSPACE / "hospital_airgap_gp/scripts"
    live = (
        WORKSPACE
        / "hospital_airgap_gp/force_prior_replay_table_scan2/live_client"
    )
    for import_dir in (scripts, live):
        if str(import_dir) not in sys.path:
            sys.path.insert(0, str(import_dir))

    from amplitude_phase_model import (  # pylint: disable=import-outside-toplevel
        AmplitudePhaseModelConfig,
        ForcePriorResult,
        OnlineAmplitudePhaseGP,
        constant_mean,
    )
    from compare_original_client_outer_in import (  # pylint: disable=import-outside-toplevel
        snap_route_to_measured_points,
    )

    artifact_path = (
        WORKSPACE
        / "hospital_airgap_gp/results/four_direction_predictive_loss_gp_v3"
        / "amplitude_phase_predictive_loss_v3_candidate.json"
    )
    with artifact_path.open() as stream:
        artifact = json.load(stream)
    model = AmplitudePhaseModelConfig.load(artifact_path)
    route_config = artifact["route"]

    with np.load(map_path, allow_pickle=False) as data:
        coords = np.asarray(data["coords"], dtype=np.float64)
        amplitude = np.asarray(data["amplitude_error_log"], dtype=np.float64)
        phase = np.asarray(data["phase_error_log"], dtype=np.float64)
        dense_centroid = np.asarray(data["original_centroid"], dtype=np.float64)

    bounds = (
        float(np.min(coords[:, 0])), float(np.max(coords[:, 0])),
        float(np.min(coords[:, 1])), float(np.max(coords[:, 1])),
    )
    inset = float(route_config["inset_mm"])
    inset_bounds = (
        bounds[0] + inset, bounds[1] - inset,
        bounds[2] + inset, bounds[3] - inset,
    )
    route_vertices_ = rectangular_spiral_vertices(
        inset_bounds, float(route_config["pitch_mm"])
    )
    route, _ = sample_polyline(
        route_vertices_, float(route_config["monitor_update_distance_mm"])
    )
    indices, _, _, _ = snap_route_to_measured_points(
        coords, route, float(route_config["spot_size_mm"]) / 2.0
    )
    prior = ForcePriorResult(
        active=False,
        status="THZ-ONLY FALLBACK",
        reason="historical hospital replay has no synchronized force transient",
        amplitude_mean=constant_mean(model.amplitude.target_mean),
        phase_mean=constant_mean(model.phase.target_mean),
        contact=None,
        sample_count=0,
        topic="",
        frame_id="",
    )
    gp = OnlineAmplitudePhaseGP(model, bounds, query_spacing_mm=0.5)
    gp.query_coords = coords.copy()
    gp.grid_shape = (len(coords),)
    prediction = gp.predict(
        coords[indices], amplitude[indices], phase[indices], prior
    )
    return {
        "coords": coords,
        "route": route,
        "prediction": prediction,
        "dense_centroid": dense_centroid,
        "bounds": bounds,
    }


def draw_hospital_probability(ax, payload, title, outcome, global_case=False):
    """Draw one frozen hospital replay in the stored THz coordinate frame."""
    coords = payload["coords"]
    prediction = payload["prediction"]
    image = ax.tripcolor(
        coords[:, 0], coords[:, 1], prediction.gap_probability,
        cmap="RdYlBu_r", vmin=0.0, vmax=1.0, shading="gouraud",
        rasterized=True,
    )
    ax.plot(
        payload["route"][:, 0], payload["route"][:, 1],
        color="#252525", lw=0.48, alpha=0.58,
    )
    dense = payload["dense_centroid"]
    gp_centroid = np.asarray(prediction.centroid, dtype=float)
    ax.plot(
        [dense[0], gp_centroid[0]], [dense[1], gp_centroid[1]],
        color="#542788", lw=0.75, linestyle=":", zorder=6,
    )
    ax.scatter(
        dense[0], dense[1], marker="+", color="#00A6D6",
        s=42, linewidths=1.35, zorder=7,
    )
    ax.scatter(
        gp_centroid[0], gp_centroid[1], marker="*", facecolor="#F4D03F",
        edgecolor="#542788", s=54, linewidths=0.75, zorder=8,
    )
    offset = float(np.linalg.norm(dense - gp_centroid))
    ax.text(
        0.03, 0.035,
        (f"{outcome}\n$\\Delta c={offset:.2f}$ mm"
         + (" (diagnostic)" if global_case else "")),
        transform=ax.transAxes, ha="left", va="bottom", fontsize=5.25,
        color="#202020",
        bbox={"facecolor": "white", "edgecolor": "#666666",
              "linewidth": 0.45, "alpha": 0.90, "pad": 1.1},
    )
    ax.set_title(title, fontsize=6.45, pad=1.5)
    ax.set_xlim(payload["bounds"][0], payload["bounds"][1])
    ax.set_ylim(payload["bounds"][2], payload["bounds"][3])
    ax.set_aspect("equal")
    ax.set_xticks([-10, 0, 10]); ax.set_yticks([-10, 0, 10])
    ax.tick_params(labelsize=5.0, length=1.5, pad=1)
    ax.set_xlabel("THz $x$ (mm)", fontsize=5.6, labelpad=1)
    ax.set_ylabel("THz $y$ (mm)", fontsize=5.6, labelpad=1)
    return image


def build_hospital_case_study():
    """Clinical context, endoscope evidence, and two frozen replays."""
    t065_root = WORKSPACE / "24.01.26/T065/_airgap_review/external_photos"
    t067_root = WORKSPACE / "24.01.26/T067/_airgap_review/external_photos"
    comparison_root = (
        WORKSPACE
        / "hospital_airgap_gp/results/hospital_original_client_comparison/maps"
    )
    cases = [
        {
            "photo": t065_root / "Photos/IMG_4129.JPEG",
            "photo_crop": (500, 330, 1940, 1450),
            "raw": t065_root / "control_endoscope.jpg",
            "processed": t065_root / "control_endoscope_processed.jpg",
            "map": comparison_root
            / "24.01.26__T065__control_1769255821_comparison.npz",
            "photo_title": "(a) T065 healthy control contact",
            "raw_title": "(b) Raw endoscope",
            "processed_title": "(c) Cropped endoscope",
            "map_title": "(d) Bed-trained GP replay",
            "outcome": "global response $\\rightarrow$ hold",
            "global": True,
        },
        {
            # Side photograph illustrates the same patient's subsequent
            # adjacent-control contact. The endoscope and map below are the
            # matched T067 ROI evidence and are labelled separately in print.
            "photo": t067_root / "Photos/IMG_4146.JPEG",
            "photo_crop": (90, 300, 1430, 1750),
            "raw": t067_root / "ROI_endoscope.jpg",
            "processed": t067_root / "ROI_endoscope_processed.jpg",
            "map": comparison_root
            / "24.01.26__T067__ROI_1769266892_comparison.npz",
            "photo_title": "(e) Clinical contact context",
            "raw_title": "(f) T067 ROI endoscope",
            "processed_title": "(g) Cropped ROI view",
            "map_title": "(h) Bed-trained T067-ROI GP",
            "outcome": "actionable local response: left",
            "global": False,
        },
    ]

    fig, axes = plt.subplots(
        2, 4, figsize=(7.05, 3.72), constrained_layout=True,
        gridspec_kw={"width_ratios": [1.38, 1.05, 0.94, 1.24]},
    )
    probability_image = None
    for row, case in enumerate(cases):
        photo = load_cropped_photo(case["photo"], case["photo_crop"])
        axes[row, 0].imshow(photo)
        axes[row, 0].set_title(case["photo_title"], fontsize=6.45, pad=1.5)
        axes[row, 0].set_xticks([]); axes[row, 0].set_yticks([])
        if row == 0:
            axes[row, 0].annotate(
                "marked ROI", xy=(690, 650), xytext=(1010, 925),
                fontsize=5.7, weight="bold", color=BLUE,
                arrowprops={"arrowstyle": "->", "color": BLUE,
                            "lw": 1.05, "mutation_scale": 7},
            )
            axes[row, 0].annotate(
                "control contact", xy=(515, 375), xytext=(850, 155),
                fontsize=5.7, weight="bold", color=ORANGE,
                arrowprops={"arrowstyle": "->", "color": ORANGE,
                            "lw": 1.05, "mutation_scale": 7},
            )
        else:
            axes[row, 0].text(
                0.03, 0.04, "context view (not time-registered)",
                transform=axes[row, 0].transAxes, fontsize=5.0,
                color="#333333", ha="left", va="bottom",
                bbox={"facecolor": "white", "edgecolor": "none",
                      "alpha": 0.82, "pad": 0.7},
            )

        with Image.open(case["raw"]) as source:
            raw = np.asarray(ImageOps.exif_transpose(source).convert("RGB"))
        with Image.open(case["processed"]) as source:
            processed = np.asarray(
                ImageOps.exif_transpose(source).convert("RGB")
            )
        axes[row, 1].imshow(raw)
        axes[row, 1].set_title(case["raw_title"], fontsize=6.45, pad=1.5)
        axes[row, 2].imshow(processed)
        axes[row, 2].set_title(case["processed_title"], fontsize=6.45, pad=1.5)
        for column in (1, 2):
            axes[row, column].set_xticks([]); axes[row, column].set_yticks([])
            axes[row, column].text(
                0.03, 0.035, "unregistered view",
                transform=axes[row, column].transAxes,
                fontsize=5.0, color="#333333", ha="left", va="bottom",
                bbox={"facecolor": "white", "edgecolor": "none",
                      "alpha": 0.80, "pad": 0.7},
            )

        payload = replay_frozen_hospital_case(case["map"])
        probability_image = draw_hospital_probability(
            axes[row, 3], payload, case["map_title"], case["outcome"],
            global_case=case["global"],
        )

    for ax in axes[:, :3].ravel():
        for spine in ax.spines.values():
            spine.set_color("#555555"); spine.set_linewidth(0.55)
    cbar = fig.colorbar(
        probability_image, ax=list(axes[:, 3]), fraction=0.085, pad=0.025,
    )
    cbar.set_label("$P$(air-like)", fontsize=5.8, labelpad=2)
    cbar.ax.tick_params(labelsize=5.0, length=1.5)
    fig.savefig(
        OUT / "hospital_case_study.pdf", dpi=300,
        bbox_inches="tight", pad_inches=0.025,
    )
    fig.savefig(
        OUT / "hospital_case_study.png", dpi=260,
        bbox_inches="tight", pad_inches=0.025,
    )
    plt.close(fig)


def completed_correction_pairs(group):
    rows = []
    pattern = WORKSPACE / f"xg2/xg/{group}/**/validation_summary.csv"
    for path in glob.glob(str(pattern), recursive=True):
        with open(path, newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                if row.get("status") != "completed":
                    continue
                published = row.get("publish_apply_rotation", "").strip().lower()
                if published in {"true", "1", "yes"}:
                    applied = True
                elif published in {"false", "0", "no"}:
                    applied = False
                else:
                    rounds = row.get("correction_round_count", "")
                    if rounds:
                        applied = float(rounds) > 0
                    else:
                        # Early surrogate logs predate the explicit publication
                        # flag; a non-hold pre-decision denotes an executed turn.
                        applied = (
                            row.get("pre_direction") not in ("", "good_contact")
                        )
                if not applied or not row.get("pre_gap_area_fraction") or not row.get("post_gap_area_fraction"):
                    continue
                rows.append((float(row["pre_gap_area_fraction"]),
                             float(row["post_gap_area_fraction"])))
    return rows


def completed_pre_scan_times():
    """Return logged full-route and genuinely shortened pre-scan wall times."""
    full_route = []
    early_stop = []
    pattern = WORKSPACE / "xg2/xg/**/validation_summary.csv"
    for summary_name in glob.glob(str(pattern), recursive=True):
        summary = Path(summary_name)
        with summary.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                if row.get("status") != "completed":
                    continue
                remote_npz = row.get("pre_airgap_npz", "")
                if not remote_npz:
                    continue
                trial_name = Path(remote_npz).parent.parent.name
                local_npz = summary.parent / trial_name / "pre_correction" / "airgap_detection.npz"
                if not local_npz.exists():
                    continue
                data = np.load(local_npz, allow_pickle=False)
                if not {"scan_started_wall", "scan_completed_wall"}.issubset(data.files):
                    continue
                duration = float(data["scan_completed_wall"]) - float(data["scan_started_wall"])
                if not np.isfinite(duration) or duration <= 0:
                    continue
                value = row.get("pre_early_stop_executed", "").strip().lower()
                is_early = value in {"true", "1", "yes"}
                saved_text = row.get("pre_actual_saved_distance_mm", "").strip()
                saved_distance = float(saved_text) if saved_text else 0.0
                if is_early and saved_distance > 1e-9:
                    early_stop.append(duration)
                else:
                    # An endpoint early-stop flag saves no travel and belongs
                    # to the full-distance cohort for timing comparisons.
                    full_route.append(duration)
    return np.asarray(full_route), np.asarray(early_stop)


def completed_dense_traversal_times():
    """Return traversal-only times from completed 22-line dense rasters."""
    values = []
    pattern = WORKSPACE / "xg2/xg/**/full_z_scan.npz"
    for name in glob.glob(str(pattern), recursive=True):
        data = np.load(name, allow_pickle=True)
        if not bool(data.get("acquisition_complete", False)):
            continue
        if not {"image_start", "image_end"}.issubset(data.files):
            continue
        duration = float(data["image_end"]) - float(data["image_start"])
        if np.isfinite(duration) and duration > 0:
            values.append(duration)
    return np.asarray(values)


def build_summary_metrics():
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 2.45), constrained_layout=True)

    ax = axes[0]
    full_route, early_stop = completed_pre_scan_times()
    dense = completed_dense_traversal_times()
    groups = [dense, full_route, early_stop]
    labels = ["Dense zig-zag", "Full-distance sparse", "Shortened prefix"]
    colors = ["#A7A7A7", BLUE, ORANGE]
    medians = np.asarray([np.median(values) for values in groups])
    quartiles = np.asarray([np.quantile(values, [0.25, 0.75]) for values in groups])
    ypos = np.arange(3)
    ax.barh(ypos, medians, color=colors, alpha=0.86, height=0.55)
    ax.errorbar(
        medians, ypos,
        xerr=np.vstack([medians - quartiles[:, 0], quartiles[:, 1] - medians]),
        fmt="none", ecolor="#303030", elinewidth=1.0, capsize=2.5,
    )
    for y, median, upper, values in zip(ypos, medians, quartiles[:, 1], groups):
        ax.text(max(median, upper) + 7.0, y, f"{median:.1f} s ($n={len(values)}$)",
                va="center", fontsize=7.0, color="#202020")
    ax.set_yticks(ypos, labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 310)
    ax.set_xlabel("Recorded scan time (s)", fontsize=8)
    ax.set_title("(f) Diagnostic acquisition time", fontsize=8.5)
    ax.tick_params(labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)

    ax = axes[1]
    surrogate = np.asarray(completed_correction_pairs("airgap_validation"))
    human = np.asarray(completed_correction_pairs("human_airgap_validation"))
    ax.plot([0, 1], [0, 1], "--", lw=1, color="#777777", label="no change")
    ax.scatter(surrogate[:, 0], surrogate[:, 1], marker="s", s=34,
               color=BLUE, edgecolor="white", linewidth=0.5,
               label=f"bed surface ({len(surrogate)})")
    ax.scatter(human[:, 0], human[:, 1], marker="o", s=34,
               color=ORANGE, edgecolor="white", linewidth=0.5,
               label=f"human ({len(human)})")
    ax.fill_between([0, 1], [0, 1], [0, 0], color="#EAF4EA", alpha=0.65, zorder=-2)
    ax.axhspan(-0.02, 0.05, color="#DDEBFA", alpha=0.75, zorder=-3)
    ax.text(0.72, 0.08, "improved", color="#3B7A3B", fontsize=7.5)
    ax.text(0.98, 0.024, r"$<5\%$: contact adequate", color=BLUE,
            fontsize=6.8, ha="right", va="center")
    ax.set_xlim(-0.02, 1.0)
    ax.set_ylim(-0.02, 1.0)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("Supported gap fraction before", fontsize=8)
    ax.set_ylabel("Supported gap fraction after", fontsize=8)
    ax.set_title("(g) Executed correction trials", fontsize=8.5)
    ax.legend(frameon=False, fontsize=7, loc="upper left")
    ax.tick_params(labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)

    fig.savefig(OUT / "summary_metrics.pdf", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(OUT / "summary_metrics.png", dpi=220,
                bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)


def reshape_prediction(data, key):
    """Reshape a flattened v3 prediction using the saved query grid."""
    query = data["query_coords"]
    ux = np.unique(query[:, 0])
    uy = np.unique(query[:, 1])
    return ux, uy, data[key].reshape(len(uy), len(ux))


def build_runtime_gp_fields():
    """Publication rendering of one actual pre-correction validation run."""
    path = (
        WORKSPACE / "xg2/xg/airgap_validation/airgap_xy_validation_20260811_123340"
        / "trial_001_xm06p0_yp04p0_attempt_01/pre_correction/airgap_detection.npz"
    )
    data = np.load(path, allow_pickle=True)
    model = json.loads(str(data["model_config"].item()))
    shadow = json.loads(str(data["shadow_correction"].item()))
    ux, uy, amplitude = reshape_prediction(data, "predicted_amplitude_mean")
    _, _, phase = reshape_prediction(data, "predicted_phase_mean")
    _, _, amplitude_lower = reshape_prediction(data, "predicted_amplitude_lower")
    _, _, amplitude_upper = reshape_prediction(data, "predicted_amplitude_upper")
    _, _, phase_lower = reshape_prediction(data, "predicted_phase_lower")
    _, _, phase_upper = reshape_prediction(data, "predicted_phase_upper")
    _, _, covered = reshape_prediction(data, "predicted_covered_mask")
    _, _, state = reshape_prediction(data, "predicted_decision_state")
    route = data["route_vertices"]

    amp_half_width = (amplitude_upper - amplitude_lower) / 2.0
    phase_half_width = (phase_upper - phase_lower) / 2.0
    normalized_width = np.maximum(
        amp_half_width / float(model["amplitude"]["target_std"]),
        phase_half_width / float(model["phase"]["target_std"]),
    )
    normalized_width = np.ma.masked_where(covered == 0, normalized_width)
    extent = [ux.min(), ux.max(), uy.min(), uy.max()]
    threshold = float(model["base_threshold"])

    fig, axes = plt.subplots(1, 4, figsize=(10.6, 2.65), constrained_layout=True)
    mean_limits = (-2.4, 0.5)
    for ax, field, title in zip(
        axes[:2],
        [amplitude, phase],
        ["(a) Amplitude posterior", "(b) Phase posterior"],
    ):
        im = ax.imshow(
            field, origin="lower", extent=extent, cmap="viridis",
            vmin=mean_limits[0], vmax=mean_limits[1], interpolation="nearest",
            aspect="equal",
        )
        ax.contour(ux, uy, field, levels=[threshold], colors="white",
                   linewidths=0.9, linestyles="--")
        ax.set_title(title, fontsize=8.3, pad=2)
        cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.025)
        cbar.set_label("log loss", fontsize=6.7)
        cbar.ax.tick_params(labelsize=6)

    uncertainty_cmap = plt.get_cmap("YlOrBr").copy()
    uncertainty_cmap.set_bad("#D6D6D6")
    im = axes[2].imshow(
        normalized_width, origin="lower", extent=extent,
        cmap=uncertainty_cmap, vmin=0.0,
        vmax=float(np.nanpercentile(normalized_width.compressed(), 95)),
        interpolation="nearest", aspect="equal",
    )
    axes[2].set_title("(c) Supported uncertainty", fontsize=8.3, pad=2)
    cbar = fig.colorbar(im, ax=axes[2], fraction=0.046, pad=0.025)
    cbar.set_label("max normalized half-width", fontsize=6.7)
    cbar.ax.tick_params(labelsize=6)

    state_cmap = ListedColormap(["#4C86C6", "#D6D6D6", "#F2A65A"])
    state_norm = BoundaryNorm([-0.5, 0.5, 1.5, 2.5], state_cmap.N)
    state_image = axes[3].imshow(
        state, origin="lower", extent=extent, cmap=state_cmap,
        norm=state_norm, interpolation="nearest", aspect="equal",
    )
    centroid = np.asarray(shadow["legacy_centroid_thz_mm"], dtype=float)
    # Show the geometric quantity used for online state stability separately
    # from the solid probability-gradient correction direction.
    axes[3].plot(
        [0.0, centroid[0]], [0.0, centroid[1]],
        linestyle="--", color="white", lw=2.0, alpha=0.95, zorder=5,
    )
    axes[3].plot(
        [0.0, centroid[0]], [0.0, centroid[1]],
        linestyle="--", color="#6F2C91", lw=0.9, alpha=0.95, zorder=6,
    )
    axes[3].scatter(
        [0.0], [0.0], marker="x", s=24, color="#6F2C91",
        linewidth=1.25, zorder=7,
    )
    axes[3].scatter(
        [centroid[0]], [centroid[1]], marker="o", s=25,
        facecolor="white", edgecolor="#6F2C91", linewidth=1.1, zorder=7,
    )
    axes[3].text(
        0.48 * centroid[0] - 0.35, 0.48 * centroid[1], r"$\delta_t$",
        fontsize=6.4, color="#6F2C91", weight="bold", zorder=8,
        bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.78,
              "pad": 0.35},
    )
    axes[3].text(0.35, 0.55, r"$c_0$", fontsize=6.1, color="#6F2C91",
                 weight="bold", zorder=8)
    axes[3].text(
        centroid[0] + 0.35, centroid[1] + 0.35, r"$c_t$",
        fontsize=6.1, color="#6F2C91", weight="bold", zorder=8,
    )
    direction = np.asarray(shadow["direction_thz_xy"], dtype=float)
    axes[3].arrow(
        0, 0, 6.3 * direction[0], 6.3 * direction[1], width=0.16,
        head_width=0.85, head_length=1.0, length_includes_head=True,
        color="#111111", zorder=5,
    )
    axes[3].set_title("(d) Contact decision", fontsize=8.3, pad=2)
    cbar = fig.colorbar(
        state_image, ax=axes[3], fraction=0.046, pad=0.025,
        ticks=[0, 1, 2], boundaries=[-0.5, 0.5, 1.5, 2.5],
    )
    cbar.ax.set_yticklabels(["contact", "uncertain", "air gap"])
    cbar.ax.tick_params(labelsize=6)
    for ax in axes:
        ax.plot(route[:, 0], route[:, 1], color="#202020", lw=0.55, alpha=0.65)
        ax.set_xlim(-11, 11); ax.set_ylim(-11, 11)
        ax.set_xticks([-10, 0, 10]); ax.set_yticks([-10, 0, 10])
        ax.tick_params(labelsize=6.5, length=2)
        ax.set_xlabel("THz $x$ (mm)", fontsize=6.8)
    axes[0].set_ylabel("THz $y$ (mm)", fontsize=6.8)
    fig.savefig(OUT / "runtime_gp_fields.pdf", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(OUT / "runtime_gp_fields.png", dpi=220,
                bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)


if __name__ == "__main__":
    build_system_pipeline()
    build_route_selection()
    build_pre_post_examples()
    build_validation_photo_strip()
    build_validation_evidence_strip()
    build_hospital_case_study()
    build_summary_metrics()
    build_runtime_gp_fields()
