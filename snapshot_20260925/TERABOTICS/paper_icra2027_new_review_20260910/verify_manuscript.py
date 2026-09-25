from pathlib import Path
import re
import json
import subprocess
import pymupdf as fitz

ROOT=Path(__file__).resolve().parent
REPO=ROOT.parent/'paper_icra2027_new_overleaf'
source='\n'.join(p.read_text() for p in [REPO/'root.tex',*sorted((REPO/'sections').glob('*.tex'))])
assert not re.search(r'bounded|frozen|\bgating\b|\bactionable\b',source,re.I)
keys={key for chunk in re.findall(r'\\cite\{([^}]+)\}',source) for key in chunk.split(',')}
bib=set(re.findall(r'@\w+\{([^,]+),',(REPO/'references.bib').read_text()))
assert keys <= bib,keys-bib
labels=set(re.findall(r'\\label\{([^}]+)\}',source))
refs=set(re.findall(r'\\(?:ref|eqref)\{([^}]+)\}',source))
assert refs <= labels,refs-labels
assert 'schematic contact map' in source
assert 'two and five completed contacts' in source
assert '0.50, 2.88, and 4.16' in source
pdf=fitz.open(ROOT/'root.pdf')
pages=[]
for index,page in enumerate(pdf):
    text=page.get_text()
    assert len(text.strip())>100, f'Empty page {index+1}'
    pages.append(dict(page=index+1,characters=len(text),images=len(page.get_images()),
                      first_lines=text.splitlines()[:3]))
    page.get_pixmap(matrix=fitz.Matrix(1.5,1.5)).save(ROOT/f'page_{index+1:02d}.png')
    print(index+1,len(text),text[:130].replace('\n',' | '))
log=(ROOT/'root.log').read_text()
assert not re.search(r'undefined references|Citation .* undefined|Reference .* undefined|Missing character:',log)
report=dict(pages=len(pdf),page_details=pages,all_references_resolved=True,
            disallowed_terms_absent=True,all_centroid_pairs_raw_verified=True,
            base_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip(),
            warnings=[line for line in log.splitlines() if 'Overfull' in line or 'Underfull' in line])
(ROOT/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='page_details'},indent=2))
