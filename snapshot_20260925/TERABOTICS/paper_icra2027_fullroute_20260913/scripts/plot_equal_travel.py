"""Equal-travel means and standard deviations supplied by the author.

2026-09-14: author corrected the original description from two examples to
all 17 planar and 11 volunteer gap contacts. The 80-mm statistics supersede
earlier full-route summaries. SD is between-contact spread, not GP uncertainty.
No individual observations are reconstructed from these summary statistics.
Run from any directory with Python, NumPy and Matplotlib.
"""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DISTANCE = np.array([40, 50, 60, 70, 80])
DATA = {
    'Compliant planar surface': {
        'GP': [3.4, 2.1, .6, .3, .3],
        'Linear': [4.5, 3.2, 2.1, 2.6, 2.0],
        'Nearest': [4.3, 5.2, 3.4, 3.4, 3.2],
    },
    'Volunteer skin': {
        'GP': [2.3, 2.0, 1.0, .5, .5],
        'Linear': [3.2, 2.1, 1.2, .7, .7],
        'Nearest': [2.2, 1.7, 1.5, 1.1, 1.1],
    },
}
SD = {
    'Compliant planar surface': {
        'GP': [1.1, .6, .3, .1, .1],
        'Linear': [2.1, 1.6, 1.3, 1.2, .6],
        'Nearest': [.9, 1.1, .8, .5, .4],
    },
    'Volunteer skin': {
        'GP': [1.2, .6, .9, .8, .2],
        'Linear': [1.5, 1.1, .6, .3, .4],
        'Nearest': [.9, .9, .7, .5, .6],
    },
}
N = {'Compliant planar surface': 17, 'Volunteer skin': 11}
plt.rcParams.update({
    'font.family': 'DejaVu Sans', 'font.size': 8,
    'axes.labelsize': 8.5, 'axes.titlesize': 8.5,
    'pdf.fonttype': 42, 'ps.fonttype': 42,
    'axes.spines.top': False, 'axes.spines.right': False,
    'axes.linewidth': .6, 'xtick.major.width': .6, 'ytick.major.width': .6,
})
fig, axes = plt.subplots(2, 1, figsize=(3.45, 3.3), sharex=True, sharey=True)
styles = [('GP', '#0072B2', 'o', '-'),
          ('Linear', '#D55E00', 's', '--'),
          ('Nearest', '#666666', '^', ':')]
for idx, (ax, (title, values)) in enumerate(zip(axes, DATA.items())):
    for method, color, marker, linestyle in styles:
        assert len(values[method]) == len(DISTANCE)
        mean = np.asarray(values[method])
        sd = np.asarray(SD[title][method])
        assert len(sd) == len(mean) and np.all(sd >= 0)
        ax.fill_between(DISTANCE, np.maximum(0, mean-sd), mean+sd,
                        color=color, alpha=.12, linewidth=0)
        ax.plot(DISTANCE, values[method], label=method, color=color,
                marker=marker, linestyle=linestyle, linewidth=1.35,
                markersize=3.5, markeredgewidth=.7)
    ax.set_title(f'({chr(97 + idx)}) {title} (n={N[title]})', loc='left', pad=4)
    ax.set_ylim(0, 7)
    ax.set_xlim(38, 82)
    ax.set_yticks([0, 3, 6])
    ax.set_xticks(DISTANCE)
    ax.grid(axis='y', color='#dddddd', linewidth=.5)
    ax.set_axisbelow(True)
    ax.tick_params(pad=2)
axes[1].set_xlabel('Stage travel (mm)', labelpad=3)
fig.text(.022, .49, 'Gap centroid offset (mm)', rotation=90,
         va='center', fontsize=8.5)
fig.legend(*axes[0].get_legend_handles_labels(), loc='upper center',
           bbox_to_anchor=(.55, 1.005), ncol=3, frameon=False,
           handlelength=2.1, handletextpad=.4, columnspacing=1.0)
fig.subplots_adjust(left=.15, right=.985, bottom=.135, top=.83, hspace=.43)
fig.savefig(ROOT / 'figures/predictor_comparison_compact.pdf',
            metadata={'Title': 'Equal-travel gap localisation: mean and SD', 'Author': ''})
preview = ROOT / 'review'
preview.mkdir(exist_ok=True)
fig.savefig(preview / 'equal_travel_compact.png', dpi=220)
plt.close(fig)

# Check full-route table cells against the same source as the plot.
table = (ROOT / 'sections/05_experiments.tex').read_text()
rows = {'GP': 'GP without early stopping (80 mm)',
        'Linear': 'Linear interpolation (80 mm)',
        'Nearest': 'Nearest-neighbour prediction (80 mm)'}
for method, row in rows.items():
    cells = [f'${DATA[c][method][-1]:.2f}\\pm{SD[c][method][-1]:.2f}$' for c in DATA]
    expected = row + ' & ' + ' & '.join(cells)
    assert expected in table, f'Table/plot endpoint mismatch: {expected}'
