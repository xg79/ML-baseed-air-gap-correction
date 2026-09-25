"""Compose paper figures without synthesising or changing photographic pixels."""
from pathlib import Path
import io
import json
import pymupdf as fitz
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from matplotlib.colors import ListedColormap, BoundaryNorm

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / 'paper_icra2027_overleaf/figures'
OUT = ROOT / 'manuscript/figures'
OUT.mkdir(exist_ok=True, parents=True)
BLUE, ORANGE = '#2F6FB0', '#D97624'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 8,
                     'pdf.fonttype': 42, 'svg.fonttype': 'none'})


def setup_panel():
    # A PDF viewport selects original panel (a); no inpainting or pixel edits.
    image_doc = fitz.open(SOURCE / 'picobot_schematic.png')
    source = fitz.open('pdf', image_doc.convert_to_pdf())
    bounds = source[0].rect
    clip = fitz.Rect(0, .067*bounds.height, .558*bounds.width, .978*bounds.height)
    output = fitz.open()
    page = output.new_page(width=clip.width, height=clip.height)
    page.show_pdf_page(page.rect, source, 0, clip=clip)
    output.save(OUT / 'setup_panel.pdf')


def flow():
    fig, ax = plt.subplots(figsize=(3.45, 2.05))
    fig.subplots_adjust(0, 0, 1, 1)
    ax.set(xlim=(0, 1), ylim=(0, 1)); ax.axis('off')
    def box(x, y, w, h, title, color):
        patch = FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.004,rounding_size=0.02',
                               linewidth=.9, edgecolor=color, facecolor='white')
        ax.add_patch(patch)
        ax.text(x+w/2,y+h/2,title,ha='center',va='center',fontsize=7.8,linespacing=1.2)
    def arrow(start, end, **kwargs):
        ax.add_patch(FancyArrowPatch(start,end,arrowstyle='-|>',mutation_scale=9,
                                    linewidth=.85,color='#555555',shrinkA=2,shrinkB=2,**kwargs))
    box(.04,.76,.34,.17,'Contact force\ninitial direction',BLUE)
    box(.60,.76,.35,.17,'Sparse THz scan\namplitude and phase',BLUE)
    box(.30,.47,.40,.19,'GP prediction\ncontact + uncertainty',BLUE)
    box(.30,.21,.40,.16,'Stable estimate\nor path complete?','#555555')
    arrow((.21,.76),(.35,.66)); arrow((.77,.76),(.64,.66))
    arrow((.50,.47),(.50,.37))
    arrow((.70,.29),(.87,.76),connectionstyle='angle,angleA=0,angleB=-90,rad=7')
    ax.text(.92,.46,'No',ha='center',fontsize=7.2)
    arrow((.30,.29),(.15,.13),connectionstyle='angle,angleA=180,angleB=90,rad=6')
    ax.text(.18,.34,'Yes',ha='center',fontsize=7.2)
    ax.text(.17,.06,'Stop scan',ha='center',va='center',fontsize=8,color=BLUE)
    arrow((.30,.06),(.44,.06))
    ax.text(.69,.06,'Tilt if needed; recheck',ha='center',va='center',fontsize=7.7,color=ORANGE)
    fig.savefig(OUT / 'contact_workflow.pdf',bbox_inches='tight',pad_inches=.035)
    plt.close(fig)


def bed_results():
    data = json.loads((ROOT / 'audit/data_audit.json').read_text())['airgap_validation']
    pairs = [r for r in data['records'] if 'centroid_offset_mm' in r]
    corrections = [r for r in data['records'] if r['applied']
                   and r['correction_policy']=='smart_bounded_v1']
    fig, axes = plt.subplots(1,2,figsize=(6.7,2.42),gridspec_kw={'width_ratios':[1,1.45]},layout='constrained')
    ax = axes[0]
    for i,r in enumerate(pairs):
        c=np.array(r['gp_centroid_thz_mm']); s=np.array(r['square_centroid_thz_mm'])
        ax.plot([c[0],s[0]],[c[1],s[1]],color='#777777',lw=.8)
        ax.scatter(*c,c=BLUE,marker='+',s=70,lw=1.4,label='GP' if i==0 else None)
        ax.scatter(*s,c=ORANGE,marker='x',s=40,lw=1.2,label='Square detector' if i==0 else None)
        mid=(c+s)/2
        ax.annotate(f'{r["centroid_offset_mm"]:.2f} mm',mid,xytext=(7,8 if i==0 else -17),
                    textcoords='offset points',fontsize=7)
    ax.set(xlim=(-11,11),ylim=(-11,11),xlabel='THz x (mm)',ylabel='THz y (mm)',
           title='(a) Gap location: two paired checks')
    ax.set_aspect('equal'); ax.legend(frameon=False,fontsize=7,loc='upper left')
    ax.grid(alpha=.16)
    ax=axes[1]
    for i,r in enumerate(corrections):
        ax.plot([0,1],[100*r['pre'],100*r['post']],color=BLUE if r['improved'] else '#969696',
                marker='o',ms=3.6,lw=1.1,alpha=.9)
    ax.axhspan(0,5,color='#DDEBFA',zorder=-1)
    ax.text(.5,6.8,'5% contact criterion',ha='center',fontsize=7,color=BLUE)
    ax.set(xticks=[0,1],xticklabels=['Before correction','After correction'],xlim=(-.12,1.12),ylim=(-2,100),
           ylabel='Estimated gap area (%)',title='(b) Four corrected bed contacts')
    ax.spines[['top','right']].set_visible(False)
    fig.savefig(OUT / 'bed_results.pdf',bbox_inches='tight',pad_inches=.04)
    fig.savefig(OUT / 'bed_results.png',dpi=200,bbox_inches='tight',pad_inches=.04)
    plt.close(fig)


def map_data(path):
    with np.load(path, allow_pickle=True) as data:
        return {k: data[k] for k in data.files}


def field(data, key):
    xy=data['query_coords']; ux=np.unique(xy[:,0]); uy=np.unique(xy[:,1])
    return ux,uy,data[key].reshape(len(uy),len(ux))


def map_axes(ax):
    ax.set(xlim=(-11,11),ylim=(-11,11),xticks=[-10,0,10],yticks=[-10,0,10])
    ax.tick_params(labelsize=6.5,length=2)
    ax.set_xlabel('THz x (mm)',fontsize=7)


def state_map(ax, data, title, direction=False):
    ux,uy,state=field(data,'predicted_decision_state')
    cmap=ListedColormap(['#4C86C6','#D6D6D6','#F2A65A'])
    im=ax.imshow(state,origin='lower',extent=[ux.min(),ux.max(),uy.min(),uy.max()],
                 cmap=cmap,norm=BoundaryNorm([-.5,.5,1.5,2.5],3),interpolation='nearest')
    route=data['coords']
    ax.plot(route[:,0],route[:,1],color='#333333',lw=.65,alpha=.7)
    if direction:
        shadow=json.loads(str(data['shadow_correction'].item()))
        d=shadow.get('direction_thz_xy')
        if d is not None:
            ax.annotate('',xy=(6.3*d[0],6.3*d[1]),xytext=(0,0),
                        arrowprops=dict(arrowstyle='-|>',color='black',lw=1.1))
    ax.set_title(title,fontsize=8,pad=5)
    map_axes(ax)
    return im


def human_examples():
    # Extract the two already cropped photo assets from the old PDF. Reuse
    # these pixels unchanged in the new vector layout; redraw data maps.
    source=fitz.open(SOURCE / 'validation_evidence_strip.pdf')
    page=source[0]
    placements=[]
    for image in page.get_images(full=True):
        for rect in page.get_image_rects(image[0]):
            if rect.width>30 and rect.height>40:
                placements.append((rect.x0,image[0]))
    placements=sorted(set(placements))
    assert len(placements)==5, placements
    photos=[]
    for i in (1,3):
        asset=source.extract_image(placements[i][1])
        photos.append(plt.imread(io.BytesIO(asset['image']),format=asset['ext']))
    trial=(ROOT.parent / 'xg2/xg/human_airgap_validation'
           '/human_airgap_validation_20260810_152307/trial_001_Sshreeya_air_gap_face')
    maps=[map_data(trial / f'{part}/airgap_detection.npz')
          for part in ['pre_correction','post_correction']]
    fig=plt.figure(figsize=(6.8,1.95))
    gs=fig.add_gridspec(1,5,width_ratios=[1.13,1.13,1,1,.06],
                       left=.005,right=.91,top=.85,bottom=.21,wspace=.25)
    axes=[fig.add_subplot(gs[0,i]) for i in range(4)]
    for ax,photo,title,label,color in zip(axes[:2],photos,
            ['(a) Before correction','(b) After correction'],['gap','contact'],[ORANGE,BLUE]):
        ax.imshow(photo,interpolation='none')
        ax.set_title(title,fontsize=8,pad=5)
        ax.set_xticks([]); ax.set_yticks([])
        ax.annotate(label,xy=(.45,.52),xytext=(.65,.78),xycoords='axes fraction',
                    fontsize=7,color=color,weight='bold',
                    arrowprops=dict(arrowstyle='->',color=color,lw=.9))
        for spine in ax.spines.values():
            spine.set_color('#555555'); spine.set_linewidth(.6)
    state_map(axes[2],maps[0],'(c) Before: THz map',direction=True)
    im=state_map(axes[3],maps[1],'(d) After: THz map')
    cax=fig.add_subplot(gs[0,4])
    bar=fig.colorbar(im,cax=cax,ticks=[0,1,2])
    bar.ax.set_yticklabels(['contact','uncertain','gap']);bar.ax.tick_params(labelsize=6.5,length=2)
    for ax in axes[2:]:
        ax.set_ylabel('')
    fig.savefig(OUT / 'human_examples.pdf',bbox_inches='tight',pad_inches=.05)
    plt.close(fig)
    (ROOT / 'audit/human_panel_provenance.json').write_text(json.dumps({
        'source':str(SOURCE / 'validation_evidence_strip.pdf'),
        'method':'Unchanged embedded photograph assets; data maps redrawn from saved NPZ arrays',
        'photo_source_panels':['b','d'], 'map_trial':str(trial.relative_to(ROOT.parent)),
        'photos_and_maps':'Different recorded examples, stated in manuscript caption'
    },indent=2)+'\n')


def runtime_fields():
    path=(ROOT.parent / 'xg2/xg/airgap_validation/airgap_xy_validation_20260811_123340'
          '/trial_001_xm06p0_yp04p0_attempt_01/pre_correction/airgap_detection.npz')
    data=map_data(path)
    model=json.loads(str(data['model_config'].item()))
    fig,axes=plt.subplots(1,4,figsize=(6.9,2.03),layout='constrained')
    for ax,key,title in zip(axes[:2],['amplitude','phase'],
                           ['(a) Amplitude prediction','(b) Phase prediction']):
        ux,uy,values=field(data,f'predicted_{key}_mean')
        im=ax.imshow(values,origin='lower',extent=[ux.min(),ux.max(),uy.min(),uy.max()],
                     cmap='viridis',vmin=-2.4,vmax=.5,interpolation='nearest')
        ax.contour(ux,uy,values,levels=[model['base_threshold']],colors='white',
                   linewidths=.75,linestyles='--')
        ax.set_title(title,fontsize=7.5,pad=5)
        bar=fig.colorbar(im,ax=ax,fraction=.048,pad=.025)
        bar.ax.tick_params(labelsize=6,length=2)
        bar.set_label('feature value',fontsize=6)
        map_axes(ax)
    widths=[]
    for key in ['amplitude','phase']:
        _,_,upper=field(data,f'predicted_{key}_upper')
        _,_,lower=field(data,f'predicted_{key}_lower')
        widths.append((upper-lower)/(2*model[key]['target_std']))
    _,_,covered=field(data,'predicted_covered_mask')
    uncertainty=np.ma.masked_where(~covered.astype(bool),np.maximum(*widths))
    cmap=plt.get_cmap('YlOrBr').copy();cmap.set_bad('#D6D6D6')
    im=axes[2].imshow(uncertainty,origin='lower',extent=[ux.min(),ux.max(),uy.min(),uy.max()],
                     cmap=cmap,vmin=0,vmax=np.percentile(uncertainty.compressed(),95),
                     interpolation='nearest')
    bar=fig.colorbar(im,ax=axes[2],fraction=.048,pad=.025)
    bar.ax.tick_params(labelsize=6,length=2);bar.set_label('relative interval width',fontsize=6)
    axes[2].set_title('(c) Prediction uncertainty',fontsize=7.5,pad=5);map_axes(axes[2])
    im=state_map(axes[3],data,'(d) Contact decision',direction=True)
    axes[3].title.set_fontsize(7.5)
    shadow=json.loads(str(data['shadow_correction'].item()))
    centroid=shadow['legacy_centroid_thz_mm']
    axes[3].scatter([0],[0],marker='x',s=16,c='#6F2C91',linewidths=1,zorder=5)
    axes[3].scatter([centroid[0]],[centroid[1]],marker='o',s=20,facecolor='white',
                    edgecolor='#6F2C91',linewidths=1,zorder=5)
    bar=fig.colorbar(im,ax=axes[3],fraction=.048,pad=.025,ticks=[0,1,2])
    bar.ax.set_yticklabels(['contact','uncertain','gap']);bar.ax.tick_params(labelsize=6,length=2)
    for ax in axes[:3]:
        route=data['route_vertices']
        ax.plot(route[:,0],route[:,1],color='#333333',lw=.55,alpha=.65)
    axes[0].set_ylabel('THz y (mm)',fontsize=7)
    fig.savefig(OUT / 'runtime_gp_fields.pdf',bbox_inches='tight',pad_inches=.04)
    plt.close(fig)


if __name__=='__main__':
    setup_panel(); flow(); bed_results(); human_examples(); runtime_fields()
