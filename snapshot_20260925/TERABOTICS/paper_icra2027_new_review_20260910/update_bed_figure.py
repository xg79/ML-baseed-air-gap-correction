"""Plot all valid initial centroid pairs and all four corrected contacts."""
from pathlib import Path
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parent
OUT=ROOT.parent/'paper_icra2027_new_overleaf/figures/bed_results.pdf'
data=json.loads((ROOT/'bed_audit.json').read_text())
pairs=[p for p in data['pairs'] if p['phase']=='pre_correction'
       and p['centroid_distance_mm'] is not None]
contacts=[c for c in data['contacts'] if c['policy']=='smart_bounded_v1' and c['applied']]
assert len(pairs)==3 and len(contacts)==4
BLUE,ORANGE='#2F6FB0','#D97624'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8,
                     'pdf.fonttype':42,'svg.fonttype':'none'})
fig,axes=plt.subplots(1,2,figsize=(6.7,2.45),
                     gridspec_kw={'width_ratios':[1,1.45]},layout='constrained')
ax=axes[0]
offsets=[(10,5),(-22,22),(-25,-22)]
for i,(p,offset) in enumerate(zip(pairs,offsets)):
    gp=np.array(p['gp_centroid']); square=np.array(p['square_centroid'])
    ax.plot([gp[0],square[0]],[gp[1],square[1]],color='#777777',lw=.8)
    ax.scatter(*gp,c=BLUE,marker='+',s=70,lw=1.4,label='GP' if i==0 else None)
    ax.scatter(*square,c=ORANGE,marker='x',s=40,lw=1.2,label='Square detector' if i==0 else None)
    ax.annotate(f'{p["centroid_distance_mm"]:.2f} mm',(gp+square)/2,xytext=offset,
                textcoords='offset points',fontsize=7,
                arrowprops=dict(arrowstyle='-',color='#888888',lw=.5),
                bbox=dict(facecolor='white',edgecolor='none',alpha=.8,pad=.6))
ax.set(xlim=(-11,11),ylim=(-11,11),xlabel='THz x (mm)',ylabel='THz y (mm)',
       title='(a) Gap location: three initial checks')
ax.set_aspect('equal');ax.legend(frameon=False,fontsize=7,loc='upper left')
ax.grid(alpha=.16)
ax=axes[1]
for c in contacts:
    ax.plot([0,1],[100*c['pre'],100*c['post']],
            color=BLUE if c['improved'] else '#969696',marker='o',ms=3.6,lw=1.1,alpha=.9)
ax.axhspan(0,5,color='#DDEBFA',zorder=-1)
ax.text(.5,6.8,'5% contact criterion',ha='center',fontsize=7,color=BLUE)
ax.set(xticks=[0,1],xticklabels=['Before correction','After correction'],
       xlim=(-.12,1.12),ylim=(-2,100),ylabel='Estimated gap area (%)',
       title='(b) Four corrected bed contacts')
ax.spines[['top','right']].set_visible(False)
fig.savefig(OUT,bbox_inches='tight',pad_inches=.04)
fig.savefig(ROOT/'bed_results_updated.png',dpi=200,bbox_inches='tight',pad_inches=.04)
plt.close(fig)
