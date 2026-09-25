"""Compact vector overview; detailed settings remain in the manuscript table."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch,FancyArrowPatch

out=Path(__file__).resolve().parent
repo=out.parent.parent/'paper_icra2027_new_overleaf'
plt.rcParams.update({'font.family':'DejaVu Sans','pdf.fonttype':42,'svg.fonttype':'none'})
fig,ax=plt.subplots(figsize=(7.2,3.25))
fig.subplots_adjust(0,0,1,1)
ax.set(xlim=(0,13),ylim=(0,5.7));ax.axis('off')
blue='#376A95'; green='#387A6D'; ink='#24364B'

def band(y,h,title,c,fill):
    ax.add_patch(FancyBboxPatch((.07,y),12.86,h,boxstyle='round,pad=0,rounding_size=.10',
                              facecolor=fill,edgecolor=c,lw=.65,zorder=0))
    ax.text(.28,y+h-.25,title,fontsize=8.5,fontweight='bold',va='center',color=c)
def box(x,y,w,h,label,c=blue,size=7.6):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0,rounding_size=.07',
                              facecolor='white',edgecolor=c,lw=.85,zorder=3))
    ax.text(x+w/2,y+h/2,label,ha='center',va='center',fontsize=size,color=ink,linespacing=1.2,zorder=4)
def arrow(points,c=green,dashed=False):
    for a,b in zip(points[:-2],points[1:-1]):
        ax.plot([a[0],b[0]],[a[1],b[1]],color=c,lw=.85,ls='--' if dashed else '-',zorder=1)
    ax.add_patch(FancyArrowPatch(points[-2],points[-1],arrowstyle='-|>',mutation_scale=8,
                                lw=.85,color=c,linestyle='--' if dashed else '-',shrinkA=0,shrinkB=1.4,zorder=2))
def note(x,y,s,c=green,size=7.1):
    ax.text(x,y,s,ha='center',va='center',fontsize=size,color=c,zorder=5,
            bbox=dict(facecolor='white',edgecolor='none',pad=1))

band(3.98,1.65,'A  Learn before deployment',blue,'#F0F5FA')
box(.32,4.32,2.48,.65,'Dense training maps\nAmplitude + phase')
box(3.48,4.73,3.25,.43,'Sparse path: GP inputs',size=7.2)
box(3.48,4.14,3.25,.43,'Other locations: targets',size=7.2)
box(7.42,4.32,2.75,.65,'Learn two GP kernels')
arrow([(2.80,4.645),(3.12,4.645),(3.12,4.945),(3.48,4.945)],blue)
arrow([(3.12,4.645),(3.12,4.355),(3.48,4.355)],blue)
arrow([(6.73,4.945),(7.07,4.945),(7.07,4.645),(7.42,4.645)],blue)
arrow([(6.73,4.355),(7.07,4.355),(7.07,4.645)],blue)
ax.text(11.56,4.65,'No dense scan\nneeded during use',ha='center',va='center',fontsize=7.3,color=blue)

band(.07,3.66,'B  Measure, decide and correct',green,'#F1F7F4')
xs=[.32,3.50,6.68,9.86]; w=2.80
labels=['Confirm contact\nUse force cue if reliable',
        'Acquire sparse THz\nWaveforms + positions',
        'Update both GPs\nGap map + uncertainty',
        'Enough evidence?\nStable contact decision']
for x,label in zip(xs,labels): box(x,2.31,w,.77,label,green)
for x in xs[:-1]: arrow([(x+w,2.695),(x+3.18,2.695)])
arrow([(8.795,4.32),(8.795,3.08)],blue,True)

# Continue only while the route has samples left; end-of-route still allows hold.
arrow([(10.40,2.31),(10.40,1.87),(4.90,1.87),(4.90,2.31)])
note(7.32,1.87,'Not yet: collect more samples')
arrow([(11.95,2.31),(11.95,1.32)])
note(11.95,1.79,'Ready or\nroute end',size=6.9)

box(5.84,.45,6.82,.87,'After stopping: keep pose, hold or correct\nFor correction: lift, tilt, restore contact',green,size=7.6)
arrow([(5.84,.885),(1.72,.885),(1.72,2.31)])
note(3.27,.885,'After correction:\ncheck contact again',size=7.2)

fig.savefig(repo/'figures/contact_workflow.pdf')
fig.savefig(out/'contact_workflow.svg')
fig.savefig(out/'contact_workflow.png',dpi=220)
plt.close(fig)
print('Generated compact training and contact-decision overview.')
