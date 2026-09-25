"""Package only manuscript dependencies; never include private audit records."""
from pathlib import Path
import hashlib
import json
import re
import zipfile

ROOT=Path(__file__).resolve().parents[1]
MANUSCRIPT=ROOT/'manuscript'


def main():
    files=[Path('root.tex'),Path('references.bib'),Path('ieeeconf.cls'),Path('IEEEtran.bst')]
    files+=sorted(p.relative_to(MANUSCRIPT) for p in (MANUSCRIPT/'sections').glob('*.tex'))
    source='\n'.join((MANUSCRIPT/p).read_text() for p in files if p.suffix=='.tex')
    figures=re.findall(r'\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}',source)
    files+=sorted({Path('figures')/p for p in figures})
    assert all((MANUSCRIPT/p).is_file() for p in files)
    forbidden=['markerless','CoTracker','hospital data','actionable','unregistered','TODO']
    assert not [term for term in forbidden if term.lower() in source.lower()]
    labels=re.findall(r'\\label\{([^}]+)\}',source)
    refs=re.findall(r'\\(?:eqref|ref)\{([^}]+)\}',source)
    assert len(labels)==len(set(labels)), 'Duplicate labels'
    assert not set(refs)-set(labels), set(refs)-set(labels)
    log=(MANUSCRIPT/'root.log').read_text(errors='replace')
    assert 'Overfull' not in log, 'Fix overfull boxes before packaging'
    unresolved=re.search(r'(?:Reference|Citation)[^\n]+undefined',log,re.I)
    assert not unresolved, 'Resolve all references before packaging'
    audit=json.loads((ROOT/'audit/data_audit.json').read_text())
    bed=audit['airgap_validation']
    assert bed['bounded_controller']==dict(n=7,corrections=4,improved=2,adequate=1)
    assert bed['square_paired']==5 and bed['square_agreed']==4
    assert round(bed['shortened']['median'],1)==33.6
    assert round(bed['full_sparse']['median'],1)==50.5
    assert round(bed['dense']['median'],1)==252.9
    archive=ROOT/'ICRA_airgap_rewrite_20260910.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as stream:
        for path in files:
            stream.write(MANUSCRIPT/path,arcname=path.as_posix())
    with zipfile.ZipFile(archive) as stream:
        assert stream.testzip() is None
        assert set(stream.namelist())==set(p.as_posix() for p in files)
    manifest={p.as_posix():hashlib.sha256((MANUSCRIPT/p).read_bytes()).hexdigest()
              for p in files}
    manifest['root.pdf']=hashlib.sha256((MANUSCRIPT/'root.pdf').read_bytes()).hexdigest()
    (ROOT/'audit/delivery_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(f'Validated {len(files)} upload files; ZIP: {archive.name}')
    print('All citations/labels resolved. No overfull boxes. Bed metrics checked.')


if __name__=='__main__':
    main()
