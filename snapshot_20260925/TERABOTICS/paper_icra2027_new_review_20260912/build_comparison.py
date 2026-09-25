"""Author-supplied comparison summaries; no raw data reprocessing.

Missing final values were supplied by the author: planar linear 2.3 mm,
and volunteer 3 force-off 1.3 mm.
"""
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
REPO = HERE.parent / 'paper_icra2027_new_overleaf'
DATA = {
    'source': 'Author-provided summaries, 2026-09-12; not raw-data verification',
    'planar_gp': [2.3,.2,1.1,1.6,1.4,.5,.3,.5,.9,.7,1.4,1.2,1.4,2.2,2.4,2.9,3.4],
    'planar_linear': [2.5,.7,.5,1.8,1.7,2.2,1.6,1.9,1.8,2,1.9,3.4,3.3,4.6,3.7,2.2,2.3],
    'planar_nearest': [6.1,2.2,.3,.8,2.3,2.2,1,2,4,3.3,2.3,4.3,1.2,.6,.7,2.5,3.8],
    'planar_gp_force_off': [2.3,.2,1.1,1.9,2.4,.5,.3,.9,1.9,.7,1.4,1.4,1.9,2.6,2.4,2.9,3.6],
    'planar_force_off_early_mm': [52,69,75,76,58,58,59,62,79,65,59,51],
    'human_force_off_offsets': [[2.2,2.1,1.8,1.6],[1.2,.6,.4],[.2,1.6,2.8,1.3]],
    'human_force_off_early_count': 12,
    'prefix_mm': [40,50,60,70,80],
    'planar_prefix': {'GP':[3.4,2.1,.6,.3,.3], 'Linear':[4.5,3.2,2.1,2.6,2], 'Nearest':[4.3,5.2,3.4,3.4,3.2]},
    'human_prefix': {'GP':[2.3,2,1,.5,.5], 'Linear':[3.2,2.1,1.2,.7,.7], 'Nearest':[2.2,1.7,1.5,1.1,1.1]},
}
(HERE/'comparison_data.json').write_text(json.dumps(DATA, indent=2)+'\n')
metrics = {}
for key in ['planar_gp', 'planar_linear', 'planar_nearest', 'planar_gp_force_off']:
    a = np.array(DATA[key])
    assert len(a) == 17
    metrics[key] = dict(n=len(a), mean=float(a.mean()), sd=float(a.std(ddof=1)))
a = np.array([v for person in DATA['human_force_off_offsets'] for v in person])
assert len(a) == 11
metrics['human_gp_force_off'] = dict(n=len(a), mean=float(a.mean()), sd=float(a.std(ddof=1)))
metrics['force_off_mean_travel_mm'] = (sum(DATA['planar_force_off_early_mm']) + 13*80)/25
metrics['force_off_estimated_s'] = metrics['force_off_mean_travel_mm']*33/52
metrics['force_travel_reduction_percent'] = 100*(1-67/metrics['force_off_mean_travel_mm'])
(HERE/'comparison_metrics.json').write_text(json.dumps(metrics, indent=2)+'\n')

plt.rcParams.update({'font.family':'DejaVu Sans', 'font.size':8, 'axes.titlesize':9,
                     'pdf.fonttype':42, 'ps.fonttype':42, 'axes.spines.top':False,
                     'axes.spines.right':False})
fig, axes = plt.subplots(1, 2, figsize=(7.1,2.6), sharex=True)
styles = [('GP','#1676aa','o'), ('Linear','#d48b22','s'), ('Nearest','#767676','^')]
for ax, key, title in zip(axes, ['planar_prefix','human_prefix'],
                         ['(a) Planar contact example','(b) Volunteer contact example']):
    for method,color,marker in styles:
        label = {'GP':'GP','Linear':'Linear + nearest fallback','Nearest':'Nearest neighbour'}[method]
        ax.plot(DATA['prefix_mm'],DATA[key][method], color=color,marker=marker,
                linewidth=1.6,markersize=4,label=label)
    ax.set_title(title,loc='left')
    ax.set_xlabel('Stage travel (mm)')
    ax.set_ylabel('Centroid offset (mm)')
    ax.set_xticks(DATA['prefix_mm'])
    ax.set_ylim(bottom=0)
    ax.grid(axis='y',alpha=.18)
handles,labels=axes[0].get_legend_handles_labels()
fig.legend(handles,labels,loc='lower center',bbox_to_anchor=(.5,.01),ncol=3,frameon=False)
fig.subplots_adjust(left=.08,right=.98,top=.87,bottom=.29,wspace=.29)
fig.savefig(REPO/'figures/predictor_comparison.pdf')
fig.savefig(HERE/'predictor_comparison.png',dpi=200)
print(json.dumps(metrics,indent=2))
