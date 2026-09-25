"""Reproduce summary statistics from author-provided processed offsets.

No raw waveform processing. Human interpolation arrays supplied 2026-09-13;
the author confirmed V1's missing linear value as 2.2 mm, in fourth place.
Times for sparse routes use the existing 52 mm / 33 s stage conversion.
The 252.9 s dense reference is a recorded mean, not a per-cohort estimate.
"""
from pathlib import Path
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
DATA={
 'source':'Author-provided processed results; not independent raw-data verification',
 'training_angles_deg': {d:list(range(0,15,2)) for d in ['-y','+y','-x','+x']},
 'planar': {
  'gp':[2.3,.2,1.1,1.6,1.4,.5,.3,.5,.9,.7,1.4,1.2,1.4,2.2,2.4,2.9,3.4],
  'linear':[2.5,.7,.5,1.8,1.7,2.2,1.6,1.9,1.8,2,1.9,3.4,3.3,4.6,3.7,2.2,2.3],
  'nearest':[6.1,2.2,.3,.8,2.3,2.2,1,2,4,3.3,2.3,4.3,1.2,.6,.7,2.5,3.8],
  'gp_force_off':[2.3,.2,1.1,1.9,2.4,.5,.3,.9,1.9,.7,1.4,1.4,1.9,2.6,2.4,2.9,3.6]},
 'human': {
  'gp':[[2.2,2.1,1.6,1.1],[1,.6,.4],[.2,.7,2.6,1.3]],
  'linear':[[3.6,2.7,4.3,2.2],[2,.3,.8],[.5,.7,1.3,3.3]],
  'nearest':[[5.6,4.3,2.2,1.1],[1.1,.9,.3],[.7,1.7,2.7,4.3]],
  'gp_force_off':[[2.2,2.1,1.8,1.6],[1.2,.6,.4],[.2,1.6,2.8,1.3]]},
 'planar_early_mm':[52,56,58,62,70,79,75,59,65,75,66,75,69,59,51,58,56,52,58],
 'planar_force_off_early_mm':[52,69,75,76,58,58,59,62,79,65,59,51],
 'human_early_mean_mm':58,
 'human_early_n':15,
 'human_total_n':18,
 'prefix_mm':[40,50,60,70,80],
 'planar_prefix':{'GP':[3.4,2.1,.6,.3,.3], 'Linear':[4.5,3.2,2.1,2.6,2], 'Nearest':[4.3,5.2,3.4,3.4,3.2]},
 'human_prefix':{'GP':[2.3,2,1,.5,.5], 'Linear':[3.2,2.1,1.2,.7,.7], 'Nearest':[2.2,1.7,1.5,1.1,1.1]}
}
metrics={}
for cohort,n in [('planar',17),('human',11)]:
 metrics[cohort]={}
 for method,values in DATA[cohort].items():
  if cohort=='human':
   assert list(map(len,values))==[4,3,4]
   values=[v for person in values for v in person]
  a=np.asarray(values,dtype=float)
  assert len(a)==n
  metrics[cohort][method]={'n':n,'mean':float(a.mean()),'sd':float(a.std(ddof=1))}
metrics['travel']={
 'planar_mean_mm':(sum(DATA['planar_early_mm'])+6*80)/25,
 'human_mean_mm':(15*58+3*80)/18,
 'planar_force_off_mean_mm':(sum(DATA['planar_force_off_early_mm'])+13*80)/25}
metrics['time_s']={k.replace('_mm','_s'):v*33/52 for k,v in metrics['travel'].items()}
metrics['time_s'].update({'complete_sparse_s':80*33/52,'square_s':75*33/52,'dense_measured_s':252.9})
metrics['savings_percent']={c:{ref:100*(1-metrics['travel'][c+'_mean_mm']/dist) for ref,dist in [('complete_sparse',80),('square',75)]} for c in ['planar','human']}
(HERE/'comparison_data.json').write_text(json.dumps(DATA,indent=2)+'\n')
(HERE/'comparison_metrics.json').write_text(json.dumps(metrics,indent=2)+'\n')
print(json.dumps(metrics,indent=2))

# Existing equal-travel examples, with consistent method names and a compact
# layout. These curves represent one contact each, not cohort means.
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8,'axes.titlesize':9,
 'pdf.fonttype':42,'ps.fonttype':42,'axes.spines.top':False,'axes.spines.right':False})
fig,axes=plt.subplots(1,2,figsize=(7.1,2.2))
styles=[('GP','#1676aa','o','GP'),('Linear','#d48b22','s','Linear interpolation'),
        ('Nearest','#767676','^','Nearest-neighbour prediction')]
for ax,key,title in zip(axes,['planar_prefix','human_prefix'],['(a) Planar contact example','(b) Volunteer contact example']):
 for method,color,marker,label in styles:
  ax.plot(DATA['prefix_mm'],DATA[key][method],color=color,marker=marker,
          linewidth=1.6,markersize=4,label=label)
 ax.set_title(title,loc='left')
 ax.set_xlabel('Stage travel (mm)');ax.set_ylabel('Gap centroid offset (mm)')
 ax.set_xticks(DATA['prefix_mm']);ax.set_ylim(bottom=0);ax.grid(axis='y',alpha=.18)
fig.legend(*axes[0].get_legend_handles_labels(),loc='lower center',bbox_to_anchor=(.5,.005),ncol=3,frameon=False)
fig.subplots_adjust(left=.075,right=.985,top=.86,bottom=.32,wspace=.30)
fig.savefig(REPO/'figures/predictor_comparison_review.pdf')
fig.savefig(HERE/'predictor_comparison_preview.png',dpi=180)
