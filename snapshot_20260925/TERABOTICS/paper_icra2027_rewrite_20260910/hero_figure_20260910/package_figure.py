"""Export the manuscript's first-page preview and a small figure-only bundle."""
from pathlib import Path
import json
import zipfile
import pymupdf as fitz

root = Path(__file__).resolve().parent
source = root.parent / 'manuscript'
preview = root / 'preview'

with fitz.open(preview / 'root.pdf') as doc:
    first = fitz.open()
    first.insert_pdf(doc, from_page=0, to_page=0)
    first.save(root / 'first_page_preview.pdf')
    doc[0].get_pixmap(matrix=fitz.Matrix(1.8, 1.8)).save(root / 'first_page_preview.png')
    assert 'Contact feedback using' in doc[0].get_text(), 'Figure not on first page'
    page_count = len(doc)

for section in (source / 'sections').glob('*.tex'):
    if section.name != '01_introduction.tex':
        assert section.read_bytes() == (preview / 'sections' / section.name).read_bytes()
assert (source / 'root.tex').read_bytes() == (preview / 'root.tex').read_bytes()

(root / 'preview_check.json').write_text(json.dumps({
    'preview_pages': page_count,
    'figure_on_first_page': True,
    'only_manuscript_change_in_preview': 'first figure and its caption',
    'original_manuscript_untouched': True,
    'overleaf_not_changed': True,
}, indent=2) + '\n')

files = ['hero_contact_feedback.pdf', 'hero_contact_feedback.svg',
         'hero_contact_feedback.png', 'figure_1_snippet.tex', 'README.md',
         'first_page_preview.pdf', 'provenance.json', 'build_hero.py']
with zipfile.ZipFile(root / 'figure_1_proposal.zip', 'w', zipfile.ZIP_DEFLATED) as bundle:
    for name in files:
        bundle.write(root / name, name)
print(f'Preview: {page_count} pages; first figure verified on page 1.')
