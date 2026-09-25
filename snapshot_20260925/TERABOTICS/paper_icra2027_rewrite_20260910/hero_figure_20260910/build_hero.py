"""Create a vector paper teaser around the existing, de-identified setup image.

The setup PDF contains its photograph and face-cover layer separately from
hardware labels. Reuse those two layers, unchanged, with their original clip
and transformation. Render the existing composition before embedding it so
the original unmasked face is not recoverable from the delivered SVG.
The contact-map inset is a labelled conceptual illustration, not data.
"""
from pathlib import Path
import base64
import hashlib
import json
import re
import pymupdf as fitz
import numpy as np
import cairosvg

ROOT=Path(__file__).resolve().parent
SOURCE=Path('/home/xg/Downloads/picobot_schematic.pdf')


def setup_asset():
    doc=fitz.open(SOURCE)
    original=doc[0].read_contents().decode('latin1')
    photo=re.search(r'6\.785 34\.926 284\.621 195\.672 re W n\nq\n.*?/x8 Do\nQ',
                    original,re.S).group()
    face=re.search(r'179 117 58 49 re W n\n.*?/x9 Do\nQ',original,re.S).group()
    retained='1 0 0 -1 0 263.622047 cm\nq\n'+photo+'\nQ\nq\n'+face+'\nQ\n'
    doc.update_stream(doc[0].get_contents()[0],retained.encode('latin1'))
    clip=fitz.Rect(6.785,34.926,291.406,230.598)
    doc[0].get_pixmap(matrix=fitz.Matrix(5,5),clip=clip,alpha=False).save(ROOT/'setup_scene.png')
    (ROOT/'provenance.json').write_text(json.dumps({
        'source':str(SOURCE),'source_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        'scene':'Original photographic layer and original face-cover layer; existing clipping/transforms retained',
        'photo_changes':'No generated pixels, retouching, background reconstruction, or altered contact geometry',
        'inset':'Conceptual drawing only, not a measured map or a registered overlay',
        'figure_role':'First-page visual summary; not quantitative evidence'
    },indent=2)+'\n')


def hero():
    photo=base64.b64encode((ROOT/'setup_scene.png').read_bytes()).decode()
    svg=['''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
      width="85mm" height="59.5mm" viewBox="0 0 1000 700">
      <defs>
       <clipPath id="sceneCrop"><rect x="340" y="30" width="660" height="535"/></clipPath>
       <marker id="blueArrow" markerWidth="9" markerHeight="9" refX="7" refY="4" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,4 L0,8" fill="#2F6FB0"/></marker>
       <marker id="orangeArrow" markerWidth="9" markerHeight="9" refX="7" refY="4" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,4 L0,8" fill="#D97624"/></marker>
      </defs>
      <rect width="1000" height="700" fill="white"/>
      <g id="setup-photograph" clip-path="url(#sceneCrop)">''']
    svg.append(f'<image x="0" y="30" width="1040" height="714.92" xlink:href="data:image/png;base64,{photo}"/>')
    svg.append('''</g>
      <g font-family="Arial, Helvetica, sans-serif" fill="#182734">
        <text x="24" y="62" font-size="32" font-weight="bold">Contact feedback</text>
        <text x="24" y="103" font-size="32" font-weight="bold">from the THz sensor</text>
        <text x="25" y="143" font-size="25" fill="#586773">No additional sensors</text>
        <text x="25" y="213" font-size="29" font-weight="bold">Predict contact</text>
      </g>
      <g id="conceptual-contact-map">''')
    x0,y0,size=25,250,275
    def xy(pt):
        x,y=pt
        return x0+(x+11)/22*size,y0+(11-y)/22*size
    route=np.array([[-7,7],[-7,-7],[7,-7],[7,7],[-3,7],[-3,-3],[3,-3],[3,3],[0,3],[0,0]],float)
    prefix=route[:5]
    def distance(pt):
        distances=[]
        for a,b in zip(prefix[:-1],prefix[1:]):
            d=b-a;t=np.clip(np.dot(pt-a,d)/np.dot(d,d),0,1)
            distances.append(np.linalg.norm(pt-a-t*d))
        return min(distances)
    # Hand-defined categories to illustrate a local predicted gap and an
    # unassessed interior. No measured values or success metrics are implied.
    n=44;step=22/n
    for row in range(n):
        for col in range(n):
            x=-11+(col+.5)*step;y=11-(row+.5)*step
            covered=distance(np.array([x,y]))<=1.5
            gap=covered and x<-5 and -5.5<y<1.5
            color='#F2A65A' if gap else '#4C86C6' if covered else '#E6E9EC'
            svg.append(f'<rect x="{x0+col*size/n:.3f}" y="{y0+row*size/n:.3f}" width="{size/n+.2:.3f}" height="{size/n+.2:.3f}" fill="{color}"/>')
    svg.append(f'<rect x="{x0}" y="{y0}" width="{size}" height="{size}" fill="none" stroke="#44505B" stroke-width="2"/>')
    def pts(points):
        return ' '.join(f'{a:.2f},{b:.2f}' for a,b in map(xy,points))
    svg.append(f'<polyline points="{pts(route[4:])}" fill="none" stroke="#9AA4AE" stroke-width="2.5" stroke-dasharray="7,5"/>')
    svg.append(f'<polyline points="{pts(prefix)}" fill="none" stroke="#182734" stroke-width="3"/>')
    sx,sy=xy(prefix[0]);ex,ey=xy(prefix[-1])
    svg.append(f'<circle cx="{sx}" cy="{sy}" r="4" fill="white" stroke="#182734" stroke-width="2"/>')
    svg.append(f'<circle cx="{ex}" cy="{ey}" r="7" fill="#182734"/>')
    svg.append(f'<path d="M{ex+1},{ey-12} L{ex+15},{ey-29}" fill="none" stroke="#182734" stroke-width="2"/>')
    svg.append(f'<text x="{ex+12}" y="{ey-36}" font-family="Arial, Helvetica, sans-serif" font-size="25" fill="#182734">Stop early</text>')
    svg.append('''</g>
      <g id="map-legend" font-family="Arial, Helvetica, sans-serif" font-size="25" fill="#44505B">
       <rect x="28" y="554" width="19" height="19" fill="#4C86C6"/><text x="57" y="573">Contact</text>
       <rect x="186" y="554" width="19" height="19" fill="#F2A65A"/><text x="215" y="573">Gap</text>
       <rect x="28" y="592" width="19" height="19" fill="#E6E9EC" stroke="#A4ADB5" stroke-width="1"/><text x="57" y="612">Not assessed</text>
      </g>
      <g id="measurement-link">
       <circle cx="828" cy="380" r="24" fill="none" stroke="white" stroke-width="8"/>
       <circle cx="828" cy="380" r="24" fill="none" stroke="#2F6FB0" stroke-width="4"/>
       <path d="M805,365 C645,235 435,218 317,318" fill="none" stroke="white" stroke-width="9"/>
       <path d="M805,365 C645,235 435,218 317,318" fill="none" stroke="#2F6FB0" stroke-width="3.5" marker-end="url(#blueArrow)"/>
       <rect x="420" y="245" width="214" height="35" rx="4" fill="white" fill-opacity=".96"/>
       <text x="527" y="271" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="26" fill="#2F6FB0">THz samples</text>
      </g>
      <g id="correction-link">
       <path d="M319,490 C375,646 853,686 849,410" fill="none" stroke="white" stroke-width="9"/>
       <path d="M319,490 C375,646 853,686 849,410" fill="none" stroke="#D97624" stroke-width="4" marker-end="url(#orangeArrow)"/>
       <rect x="424" y="598" width="334" height="39" rx="4" fill="white"/>
       <text x="591" y="626" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="28" fill="#B96620">Lift, tilt, recontact</text>
      </g>
      <text x="27" y="671" font-family="Arial, Helvetica, sans-serif" font-size="23" fill="#697680">Window inset: schematic illustration</text>
    </svg>''')
    payload='\n'.join(svg)
    (ROOT/'hero_contact_feedback.svg').write_text(payload)
    cairosvg.svg2pdf(bytestring=payload.encode(),write_to=str(ROOT/'hero_contact_feedback.pdf'))
    cairosvg.svg2png(bytestring=payload.encode(),write_to=str(ROOT/'hero_contact_feedback.png'),output_width=1800,output_height=1260)


if __name__=='__main__':
    setup_asset()
    hero()
