"""Native vector methodology diagram; no experimental images are modified."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT = Path(__file__).resolve().parent
REPO = OUT.parent.parent / 'paper_icra2027_new_overleaf'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'pdf.fonttype': 42,
                     'svg.fonttype': 'none'})
fig, ax = plt.subplots(figsize=(7.2, 4.8))
fig.subplots_adjust(0, 0, 1, 1)
ax.set(xlim=(0,13), ylim=(0,8.65))
ax.axis('off')
ink='#24364B'; blue='#376A95'; green='#387A6D'; orange='#AE7131'

def band(y,h,title,color,fill):
    ax.add_patch(FancyBboxPatch((.06,y),12.88,h,boxstyle='round,pad=0,rounding_size=0.12',
                              linewidth=.7,edgecolor=color,facecolor=fill,zorder=0))
    ax.text(.27,y+h-.25,title,fontsize=8.3,fontweight='bold',color=color,va='center')

def box(x,y,w,h,s,color=blue,fill='white',size=7.3):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0,rounding_size=0.07',
                              linewidth=.8,edgecolor=color,facecolor=fill,zorder=3))
    ax.text(x+w/2,y+h/2,s,ha='center',va='center',fontsize=size,color=ink,
            linespacing=1.22,zorder=4)

def arrow(points,color=blue,dashed=False):
    for a,b in zip(points[:-2],points[1:-1]):
        ax.plot([a[0],b[0]],[a[1],b[1]],color=color,lw=.8,
                ls='--' if dashed else '-',zorder=1)
    ax.add_patch(FancyArrowPatch(points[-2],points[-1],arrowstyle='-|>',
                                mutation_scale=7,linewidth=.8,color=color,
                                linestyle='--' if dashed else '-',zorder=2,
                                shrinkA=0,shrinkB=1.3))

def note(x,y,s,color=blue,size=6.8,ha='center'):
    ax.text(x,y,s,ha=ha,va='center',fontsize=size,color=color,zorder=5,
            bbox=dict(facecolor='white',edgecolor='none',pad=.6))

# Training information is explicitly separated into inputs and targets.
band(7.05,1.53,'A  Learn before deployment',blue,'#F0F5FA')
xs=[.30,3.46,6.62,9.78]; w=2.9
box(.30,7.38,2.9,.69,'32 dense training scans\nAmplitude + phase maps')
box(4.10,7.79,4.65,.45,'Sparse path samples: GP inputs')
box(4.10,7.18,4.65,.45,'Other locations: prediction targets')
box(9.78,7.38,2.9,.69,'Learn two GP kernels\nFrom prediction error')
arrow([(3.20,7.725),(3.70,7.725),(3.70,8.015),(4.10,8.015)])
arrow([(3.70,7.725),(3.70,7.405),(4.10,7.405)])
arrow([(8.75,8.015),(9.25,8.015),(9.25,7.725),(9.78,7.725)])
arrow([(8.75,7.405),(9.25,7.405),(9.25,7.725)])

band(1.56,5.30,'B  Assess contact and correct the probe',green,'#F1F7F4')
# Contact confirmation is required even when force is not used as a prior.
box(.30,5.47,2.65,.73,'Confirm contact\nMaintain normal force',green)
box(3.48,5.47,2.65,.73,'Check lateral force\nStrength + consistency',green)
box(6.80,5.88,2.48,.50,'Weak directional prior',green,size=7.0)
box(6.80,5.08,2.48,.50,'THz only: constant mean',green,size=7.0)
box(10.00,5.47,2.68,.73,'Set initial GP means\nUse learned kernels',green)
arrow([(2.95,5.835),(3.48,5.835)],green)
arrow([(6.13,5.835),(6.40,5.835),(6.40,6.13),(6.80,6.13)],green)
arrow([(6.40,5.835),(6.40,5.33),(6.80,5.33)],green)
note(6.40,6.37,'Yes',green,6.5)
note(6.40,5.06,'No',green,6.5)
arrow([(9.28,6.13),(9.64,6.13),(9.64,5.835),(10.,5.835)],green)
arrow([(9.28,5.33),(9.64,5.33),(9.64,5.835)],green)
arrow([(11.23,7.38),(11.23,6.20)],blue,True)

# Serpentine runtime flow keeps the force branches above the scan loop.
runtime=[(.30,'Ready to stop?\nStable + low uncertainty'),
         (3.48,'Contact map + centroid\nAssess near the path'),
         (6.80,'Update amplitude / phase\nMeans + uncertainty'),
         (10.00,'Acquire sparse THz\nWaveforms + positions')]
for x,s in runtime: box(x,3.88,2.65,.75,s,green,size=7.1)
arrow([(11.34,5.47),(11.34,4.63)],green)
arrow([(10.00,4.255),(9.45,4.255)],green)
arrow([(6.80,4.255),(6.13,4.255)],green)
arrow([(3.48,4.255),(2.95,4.255)],green)
arrow([(1.625,3.88),(1.625,3.42),(11.34,3.42),(11.34,3.88)],green)
note(6.6,3.42,'Not yet: continue sampling, up to the 80-mm route',green,7.0)
note(1.62,4.90,'Check after 40 mm',green,6.6)

# A separate lower lane shows the action and the recheck, not a new scan policy.
box(.30,2.10,2.65,.81,'Stop and decide\nGood contact: keep pose\nUnreliable direction: hold',green,size=6.9)
box(3.48,2.10,2.65,.81,'Reliable gap direction\nChoose a small tilt\nFrom gap size + confidence',green,size=6.9)
box(6.80,2.10,2.65,.81,'Lift 20 mm\nRotate about probe tip\nRestore contact force',green,size=7.0)
box(10.00,2.10,2.65,.81,'Return to contact check\nAt most two corrections',green,size=7.0)
arrow([(.65,3.88),(.65,2.91)],green)
note(.65,3.20,'Ready /\nroute end',green,6.2)
arrow([(2.95,2.505),(3.48,2.505)],green)
arrow([(6.13,2.505),(6.80,2.505)],green)
arrow([(9.45,2.505),(10.00,2.505)],green)
ax.text(6.5,1.78,'Live display: stage position  |  force prior status  |  maps and uncertainty  |  stop readiness',
        ha='center',va='center',fontsize=7.0,color=green)

band(.05,1.30,'C  Validate on separate contacts — no retraining',orange,'#FCF6EE')
valid=['25 planar contacts\n18 contacts on 3 volunteers',
       'GP → square → dense\nReference scans at same pose',
       'Correct where needed\nDense scan after recontact',
       'Compare gap centroids\nContact quality + scan travel']
for x,s in zip(xs,valid): box(x,.30,w,.59,s,orange,size=6.9)
for x in xs[:-1]: arrow([(x+w,.595),(x+3.16,.595)],orange)

fig.savefig(REPO/'figures/contact_workflow.pdf')
fig.savefig(OUT/'contact_workflow.svg')
fig.savefig(OUT/'contact_workflow.png',dpi=220)
plt.close(fig)
print('Wrote methodology PDF to manuscript; SVG and PNG to review folder.')
