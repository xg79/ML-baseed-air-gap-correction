"""Draw an editable, deterministic methodology diagram; no measurement data.

The layout was explored with imagegen, then redrawn to ensure correct arrows
and vector text. Run from any directory. Original workflow PDF is preserved.
"""
from pathlib import Path
import html
import cairosvg

OUT = Path(__file__).resolve().parents[1] / "figures"
parts = ['''<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="474" viewBox="0 0 1600 474">
<defs>
 <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="#526675"/></marker>
</defs>
<rect width="1600" height="474" fill="white"/>
<g font-family="DejaVu Sans, Arial, sans-serif" fill="#203444">
''']

def text(x, y, value, size=23, weight="normal", fill="#203444", anchor="start"):
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{html.escape(value)}</text>')

def box(x, y, w, h, fill="white", stroke="#9aaab5", radius=10):
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>')

def arrow(path, dashed=False):
    dash=' stroke-dasharray="7 5"' if dashed else ''
    parts.append(f'<path d="{path}" fill="none" stroke="#526675" stroke-width="2.2" stroke-linejoin="round" marker-end="url(#arrow)"{dash}/>')

# Learning occurs before deployment. Inputs and targets have separate roles.
box(30, 12, 1490, 70, "#f6f8fa")
text(50, 55, "TRAIN", 22, "bold", "#547082")
text(194, 55, "Dense THz maps")
arrow("M385 47 H428")
text(449, 55, "Sparse inputs / dense targets")
arrow("M816 47 H870")
text(895, 55, "Learn amplitude and phase GP kernels")
arrow("M1055 82 V105 H765 V133", dashed=True)

# Three stages during a contact. Distinct inputs into prediction.
box(30, 136, 452, 234)
box(582, 136, 350, 234)
box(1032, 136, 488, 234)
for x, n, title in [(52,"1","Measure"),(604,"2","Predict"),(1054,"3","Decide")]:
    text(x, 176, n, 26, "bold", "#2479a5")
    text(x+38, 176, title, 28, "bold")

# Conceptual inset spiral. This is not a to-scale experimental route plot.
parts.append('<path d="M75 220 H162 V295 H84 V231 H149 V282 H97 V244 H136 V270" fill="none" stroke="#4389b0" stroke-width="3"/>')
parts.append('<circle cx="75" cy="220" r="4.5" fill="#2479a5"/>')
text(195, 243, "Sparse THz samples")
text(195, 277, "along the inset path", 22)
text(53, 341, "Force cue", 23, "bold")
text(185, 341, "only if reliable", 22)
arrow("M487 234 H576")
arrow("M487 331 H576", dashed=True)

# Conceptual feature fields (not experimental heatmaps).
for x, title, shift in [(619, "Amplitude", 0), (780, "Phase", 1)]:
    text(x+53, 214, title, 21, anchor="middle")
    palette=["#d8eaf2", "#a8ccdf", "#70a6c2", "#377ca3"]
    for iy in range(4):
        for ix in range(5):
            level=max(0,min(3,(ix+iy+shift)//2))
            parts.append(f'<rect x="{x+ix*21}" y="{226+iy*21}" width="21" height="21" fill="{palette[level]}" stroke="white" stroke-width="0.6"/>')
text(757, 343, "Gap map + uncertainty", 23, anchor="middle")
arrow("M938 234 H1026")

# Decisions: continuing and rechecking are separate return paths. No motion
# arrow originates at keep or hold. Each return has one arrowhead at Measure.
text(1054, 216, "Certain and stable, or route complete?", 21)
text(1054, 251, "No: continue sampling", 23)
text(1054, 287, "Yes: keep / hold / correct", 23)
box(1053, 307, 445, 44, "#f1f7f5", "#b8ccc6", 6)
text(1064, 336, "If correct: lift → tilt → recontact", 22)
arrow("M1521 244 H1545 V406 H295 V374")
text(770, 398, "Next samples", 22, anchor="middle")
arrow("M1500 331 H1570 V451 H158 V374")
text(770, 443, "Check contact again", 22, anchor="middle")
parts.append('</g></svg>')
svg="\n".join(parts)
(OUT / "contact_workflow_compact.svg").write_text(svg)
cairosvg.svg2pdf(bytestring=svg.encode(),write_to=str(OUT / "contact_workflow_compact.pdf"))
print(OUT / "contact_workflow_compact.pdf")
