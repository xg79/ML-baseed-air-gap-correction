"""Vector illustration of the research question, not experimental evidence."""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Polygon, FancyArrowPatch

out=Path(__file__).resolve().parent
repo=out.parent.parent/'paper_icra2027_new_overleaf'
plt.rcParams.update({'font.family':'DejaVu Sans','pdf.fonttype':42,'svg.fonttype':'none'})
fig,ax=plt.subplots(figsize=(3.48,3.05))
fig.subplots_adjust(0,0,1,1)
ax.set(xlim=(0,10),ylim=(0,9));ax.axis('off')
ink='#24364B'; blue='#4A86B5'; orange='#E49A48'; gray='#DDE2E7'; skin='#E9C8AE'
def txt(x,y,s,size=7.3,ha='center',color=ink,weight='normal'):
    ax.text(x,y,s,ha=ha,va='center',fontsize=size,color=color,fontweight=weight)
def arrow(a,b,color=ink,rad=0):
    ax.add_patch(FancyArrowPatch(a,b,arrowstyle='-|>',mutation_scale=9,
        color=color,lw=1,connectionstyle=f'arc3,rad={rad}',shrinkA=0,shrinkB=1))

txt(.15,8.64,'(a) Stable force can coexist with a gap',ha='left',weight='bold')
x=np.linspace(1.0,9.0,150)
y=6.32+.72*np.sin((x-1)/8*np.pi/2)
ax.fill_between(x,5.92,y,color=skin)
ax.plot(x,y,color='#A67856',lw=1.1)
ax.fill_between(x,y,7.04,color=orange,alpha=.42)
ax.add_patch(Rectangle((1,7.04),8,.15,facecolor='#BCDCE9',edgecolor=blue,lw=.7))
ax.add_patch(Polygon([(1.4,7.19),(2.2,7.92),(7.8,7.92),(8.6,7.19)],
    facecolor='#EEF1F4',edgecolor='#8595A5',lw=.8))
arrow((5,8.33),(5,7.38),blue)
txt(6.26,8.23,'Normal force',size=6.8)
txt(.30,6.15,'Air gap',ha='left',color='#A55C16')
arrow((1.66,6.22),(2.50,6.70),orange)
txt(8.30,5.68,'Skin',size=6.8)
txt(9.12,8.00,'Quartz\nwindow',size=6.0)
arrow((9.35,7.68),(8.96,7.12),blue)

arrow((2.6,5.67),(2.6,5.08),blue)
txt(.15,4.77,'(b) Predict contact',ha='left',weight='bold',size=7.1)
txt(5.42,4.77,'(c) Correct and recheck',ha='left',weight='bold',size=7.1)

# Deliberately schematic contact field. No measured percentages or axes.
ax.add_patch(Rectangle((.60,1.54),3.47,2.72,facecolor=gray,edgecolor='#8793A0',lw=.8))
ax.add_patch(Polygon([(.60,4.26),(2.47,4.26),(2.12,3.55),(1.25,3.19),(.60,3.10)],
    facecolor=orange,edgecolor='none'))
ax.add_patch(Polygon([(2.47,4.26),(4.07,4.26),(4.07,1.54),(.60,1.54),(.60,2.06),
                     (3.48,2.06),(3.48,3.68),(2.20,3.68)],facecolor=blue,edgecolor='none'))
route=np.array([[1.02,3.88],[3.67,3.88],[3.67,1.91],[1.02,1.91]])
ax.plot(route[:,0],route[:,1],'-',color=ink,lw=.8)
ax.scatter(route[:,0],route[:,1],s=6,color=ink,zorder=3)
arrow((2.40,2.76),(1.33,3.42),ink)
txt(2.38,1.12,'Contact estimate + uncertainty',size=6.5)
arrow((4.28,2.97),(5.26,2.97),blue)

# Detached tilted probe above the skin: correction occurs after lifting.
xx=np.array([5.60,9.54]); yy=1.74+.16*(xx-5.60)
ax.fill_between(xx,1.40,yy,color=skin)
ax.plot(xx,yy,color='#A67856',lw=1)
base=np.array([[5.98,3.02],[9.08,3.52],[9.01,3.68],[5.91,3.18]])
ax.add_patch(Polygon(base,facecolor='#BCDCE9',edgecolor=blue,lw=.8))
ax.add_patch(Polygon([[5.91,3.18],[6.24,3.88],[8.59,4.26],[9.01,3.68]],
    facecolor='#EEF1F4',edgecolor='#8595A5',lw=.8))
arrow((5.63,2.12),(5.63,3.31),blue)
arrow((9.52,3.28),(9.52,2.43),blue)
arrow((7.05,4.02),(8.06,4.30),blue,rad=-.45)
txt(7.52,1.11,'Lift, tilt, restore contact',size=6.5)

for xx,c,s in [(1.03,blue,'Contact'),(4.12,gray,'Uncertain'),(7.56,orange,'Gap')]:
    ax.add_patch(Rectangle((xx,.37),.24,.24,facecolor=c,edgecolor='#86919C',lw=.35))
    txt(xx+.39,.49,s,size=6.6,ha='left')

fig.savefig(repo/'figures/contact_concept.pdf')
fig.savefig(out/'contact_concept.svg')
fig.savefig(out/'contact_concept.png',dpi=250)
print('Wrote vector concept figure; original photo montage retained unchanged.')
