"""Crop the user's native PDF page without rasterising its content."""
from pathlib import Path
import json
import shutil
import numpy as np
import pymupdf as fitz

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT.parent/'paper_icra2027_new_overleaf/figures/setup_panel.pdf'
BACKUP=ROOT/'setup_panel_original.pdf'
if not BACKUP.exists():
    shutil.copy2(SOURCE,BACKUP)
doc=fitz.open(BACKUP)
assert len(doc)==1
page=doc[0]
pix=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False,colorspace=fitz.csRGB)
rgb=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)
occupied=np.any(rgb<245,axis=2)
ys,xs=np.where(occupied)
pad=5.0
box=fitz.Rect(max(0,xs.min()/2-pad),max(0,ys.min()/2-pad),
              min(page.rect.width,(xs.max()+1)/2+pad),
              min(page.rect.height,(ys.max()+1)/2+pad))
old=list(page.rect)
page.set_cropbox(box)
doc.save(SOURCE,garbage=3,deflate=True)
page.get_pixmap(matrix=fitz.Matrix(1.8,1.8)).save(ROOT/'setup_panel_cropped.png')
(ROOT/'crop_details.json').write_text(json.dumps(dict(original_page=old,
    cropped_box=list(box),padding_pt=pad,method='native PDF CropBox; no image resampling'),indent=2)+'\n')
print('Original:',old,'Cropped:',list(box))
