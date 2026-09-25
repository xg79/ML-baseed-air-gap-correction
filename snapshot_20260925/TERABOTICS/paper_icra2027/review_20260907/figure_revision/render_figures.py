"""Re-render existing scientific figures with simpler vector labels.

Original photographs, supplied processed views and numerical inputs remain
unchanged. Existing crops are reused, with no new rotation or image synthesis.
"""
from pathlib import Path
import importlib.util
import json
import hashlib

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageOps
from matplotlib.patches import Rectangle

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[2]
BASE_PATH = WORKSPACE / 'paper_icra2027/scripts/build_figures.py'
spec = importlib.util.spec_from_file_location('original_figure_builder', BASE_PATH)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
OUT = HERE / 'figures'
OUT.mkdir(exist_ok=True)
SOURCE_FIGURES = WORKSPACE / 'paper_icra2027_overleaf/figures'
AUDIT = {'image_processing': 'Existing crops and supplied processed images reused; no new rotations or edits.',
         'photo_pair_order': 'Before/after as confirmed by author on 2026-09-07; not asserted to be the same trial as the map pair.',
         'numerical_inputs_changed': False, 'sources': {}, 'hospital_replay': []}


def record(path):
    path = Path(path)
    AUDIT['sources'][str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return path


def save(fig, name):
    fig.savefig(OUT / (name + '.pdf'), dpi=300, bbox_inches='tight', pad_inches=.03)
    fig.savefig(OUT / (name + '.png'), dpi=240, bbox_inches='tight', pad_inches=.03)
    plt.close(fig)


def route_figure():
    routes = base.route_vertices()
    titles = ['(a) Zig-zag\n200-mm travel', '(b) Perimeter first\n200-mm travel',
              '(c) Inset path\n80-mm total']
    fig, axes = plt.subplots(1, 3, figsize=(3.45, 1.78), constrained_layout=True)
    for i, (ax, vertices, title, color) in enumerate(zip(
            axes, routes, titles, [base.BLUE, base.ORANGE, base.ORANGE])):
        points, distance = base.sample_polyline(vertices)
        prefix = distance <= (200 if i < 2 else 80) + 1e-9
        if i < 2:
            ax.axhspan(-10.5, -7.8, color='#F7CFA8', alpha=.55, zorder=-2)
            ax.plot(points[:, 0], points[:, 1], color='#D0D0D0', lw=.8)
            ax.text(-10.2, -9.4, 'edge gap', fontsize=4.6, color='#8A4B18')
        else:
            ax.add_patch(Rectangle((-11, -11), 22, 22, fill=False,
                                   edgecolor='#A5A5A5', linewidth=.8, linestyle='--'))
        ax.plot(points[prefix, 0], points[prefix, 1], color=color, lw=1)
        ax.scatter(*points[0], s=10, color='#222222', zorder=3)
        ax.set_title(title, fontsize=5.9, pad=1)
        ax.set_xlim(-11.8, 11.8)
        ax.set_ylim(-11.8, 11.8)
        ax.set_aspect('equal')
        ax.set_xticks([-10, 0, 10])
        ax.set_yticks([-10, 0, 10])
        ax.tick_params(labelsize=4.7, length=1.5, pad=1)
        ax.set_xlabel('THz $x$ (mm)', fontsize=5, labelpad=1)
    axes[0].set_ylabel('THz $y$ (mm)', fontsize=5, labelpad=1)
    save(fig, 'route_selection')


def probability_panel(ax, payload, title, curved):
    coords, prediction = payload['coords'], payload['prediction']
    im = ax.tripcolor(coords[:, 0], coords[:, 1], prediction.gap_probability,
                      cmap='RdYlBu_r', vmin=0, vmax=1, shading='gouraud', rasterized=True)
    ax.plot(payload['route'][:, 0], payload['route'][:, 1], color='#252525', lw=.48, alpha=.58)
    dense = payload['dense_centroid']
    predicted = np.asarray(prediction.centroid, dtype=float)
    offset = float(np.linalg.norm(dense-predicted))
    if curved:
        # Keep the original prediction; omit an irrelevant diagnostic centroid.
        text = 'No tilt proposed'
    else:
        ax.plot([dense[0], predicted[0]], [dense[1], predicted[1]],
                color='#542788', lw=.75, linestyle=':', zorder=6)
        ax.scatter(*dense, marker='+', color='#00A6D6', s=42, linewidths=1.35, zorder=7)
        ax.scatter(*predicted, marker='*', facecolor='#F4D03F', edgecolor='#542788',
                   s=54, linewidths=.75, zorder=8)
        text = f'Left-side gap\nCentroid offset: {offset:.2f} mm'
    ax.text(.03, .035, text, transform=ax.transAxes, ha='left', va='bottom', fontsize=5.25,
            color='#202020', bbox={'facecolor':'white', 'edgecolor':'#666666',
                                  'linewidth':.45, 'alpha':.9, 'pad':1.1})
    ax.set_title(title, fontsize=6.3, pad=1.5)
    ax.set_xlim(payload['bounds'][:2]); ax.set_ylim(payload['bounds'][2:])
    ax.set_aspect('equal')
    ax.set_xticks([-10, 0, 10]); ax.set_yticks([-10, 0, 10])
    ax.tick_params(labelsize=5, length=1.5, pad=1)
    ax.set_xlabel('THz $x$ (mm)', fontsize=5.6, labelpad=1)
    ax.set_ylabel('THz $y$ (mm)', fontsize=5.6, labelpad=1)
    AUDIT['hospital_replay'].append({'curved_forehead_example':curved,
                                    'original_centroid_offset_mm':offset,
                                    'centroid_shown':not curved,
                                    'gap_probability_sha256':hashlib.sha256(
                                        np.asarray(prediction.gap_probability).tobytes()).hexdigest()})
    return im


def hospital_figure():
    comparison = WORKSPACE / 'hospital_airgap_gp/results/hospital_original_client_comparison/maps'
    cases = [
        dict(patient='T065', region='control', photo='IMG_4129.JPEG', crop=(500,330,1940,1450),
             map='24.01.26__T065__control_1769255821_comparison.npz',
             titles=['(a) Curved forehead', '(b) Endoscope view', '(c) Processed close-up', '(d) Predicted contact']),
        dict(patient='T067', region='ROI', photo='IMG_4146.JPEG', crop=(90,300,1430,1750),
             map='24.01.26__T067__ROI_1769266892_comparison.npz',
             titles=['(e) Side view', '(f) Endoscope view', '(g) Processed close-up', '(h) Predicted contact'])]
    fig, axes = plt.subplots(2, 4, figsize=(7.05,3.72), constrained_layout=True,
                              gridspec_kw={'width_ratios':[1.38,1.05,.94,1.24]})
    for row, case in enumerate(cases):
        root = WORKSPACE / '24.01.26' / case['patient'] / '_airgap_review/external_photos'
        photo = base.load_cropped_photo(record(root / 'Photos' / case['photo']), case['crop'])
        axes[row, 0].imshow(photo)
        if row == 0:
            axes[row, 0].annotate('marked ROI', xy=(690,650), xytext=(1010,925),
                fontsize=5.7, weight='bold', color=base.BLUE,
                arrowprops={'arrowstyle':'->', 'color':base.BLUE, 'lw':1.05, 'mutation_scale':7})
            axes[row, 0].annotate('control contact', xy=(515,375), xytext=(850,155),
                fontsize=5.7, weight='bold', color=base.ORANGE,
                arrowprops={'arrowstyle':'->', 'color':base.ORANGE, 'lw':1.05, 'mutation_scale':7})
        for col, suffix in [(1,'_endoscope.jpg'), (2,'_endoscope_processed.jpg')]:
            with Image.open(record(root / (case['region']+suffix))) as image:
                pixels = np.asarray(ImageOps.exif_transpose(image).convert('RGB'))
            axes[row, col].imshow(pixels)
        for col in range(3):
            axes[row,col].set_title(case['titles'][col], fontsize=6.3, pad=1.5)
            axes[row,col].set_xticks([]); axes[row,col].set_yticks([])
            for spine in axes[row,col].spines.values():
                spine.set_color('#555555'); spine.set_linewidth(.55)
        payload = base.replay_frozen_hospital_case(record(comparison / case['map']))
        im = probability_panel(axes[row,3], payload, case['titles'][3], row == 0)
    cbar = fig.colorbar(im, ax=list(axes[:,3]), fraction=.085, pad=.025)
    cbar.set_label('Air-like probability', fontsize=5.8, labelpad=2)
    cbar.ax.tick_params(labelsize=5, length=1.5)
    save(fig, 'hospital_case_study')


def validation_figure():
    with Image.open(record(SOURCE_FIGURES / 'setup_background_removed.png')) as source:
        setup = np.asarray(source.convert('RGB'))
    photo_root = Path('/home/xg/Downloads/iCloud Photos')
    before = base.load_cropped_photo(record(photo_root/'IMG_2762.JPEG'), (300,190,1380,1170))
    after = base.load_cropped_photo(record(photo_root/'IMG_2766.JPEG'), (300,190,1380,1170))
    trial = (WORKSPACE / 'xg2/xg/human_airgap_validation/human_airgap_validation_20260810_152307'
             / 'trial_001_Sshreeya_air_gap_face')
    pre = record(trial/'pre_correction/airgap_detection.npz')
    post = record(trial/'post_correction/airgap_detection.npz')
    fig, axes = plt.subplots(1,5,figsize=(7,1.92),constrained_layout=True,
                             gridspec_kw={'width_ratios':[.82,1.16,1,1.16,1]})
    axes[0].imshow(setup); axes[0].axis('off')
    axes[0].set_title('(a) Bed-surface setup', fontsize=6.7,pad=1)
    for ax, photo, title, label, color in [
        (axes[1],before,'(b) Before correction','gap',base.ORANGE),
        (axes[3],after,'(d) After correction','contact',base.BLUE)]:
        ax.imshow(photo); ax.set_title(title,fontsize=6.7,pad=1)
        ax.set_xticks([]); ax.set_yticks([])
        ax.annotate(label,xy=(485,470),xytext=(700,215),fontsize=6.2,weight='bold',color=color,
                     arrowprops={'arrowstyle':'->','color':color,'lw':1.05,'mutation_scale':7})
        for spine in ax.spines.values():
            spine.set_color('#555555'); spine.set_linewidth(.65)
    base.draw_timestamp_matched_state(axes[2],pre,'(c) Before: THz map')
    im=base.draw_timestamp_matched_state(axes[4],post,'(e) After: THz map')
    cbar=fig.colorbar(im,ax=axes[4],fraction=.075,pad=.025,ticks=[0,1,2],
                       boundaries=[-.5,.5,1.5,2.5])
    cbar.ax.set_yticklabels(['contact','uncertain','air gap'])
    cbar.ax.tick_params(labelsize=5.1)
    save(fig,'validation_evidence_strip')


if __name__ == '__main__':
    route_figure()
    hospital_figure()
    validation_figure()
    (HERE/'figure_provenance.json').write_text(json.dumps(AUDIT,indent=2)+'\n')
    print('Rendered three revised figures in '+str(OUT))
