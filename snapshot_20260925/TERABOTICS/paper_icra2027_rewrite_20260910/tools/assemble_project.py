"""Assemble an independent manuscript, leaving the Overleaf checkout untouched."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / 'paper_icra2027_overleaf'
DEST = ROOT / 'manuscript'
SOURCE_COMMIT = 'a5fdeffe35c92da49e175dad62cd09b8fd863ec3'


def bib_entries(text):
    entries = {}
    for match in re.finditer(r'@\w+\s*\{\s*([^,]+),', text):
        start = match.start()
        depth = 1
        i = match.end()
        while depth and i < len(text):
            if text[i] == '{' and text[i-1] != '\\':
                depth += 1
            elif text[i] == '}' and text[i-1] != '\\':
                depth -= 1
            i += 1
        assert depth == 0, match.group(1)
        entries[match.group(1).strip()] = text[start:i]
    return entries


def main():
    commit = subprocess.check_output(['git', '-C', str(SOURCE), 'rev-parse', 'HEAD'], text=True).strip()
    assert commit == SOURCE_COMMIT, 'Source changed; review before reassembling.'
    tex = '\n'.join(p.read_text() for p in sorted(DEST.rglob('*.tex')))
    cited = set()
    for group in re.findall(r'\\cite\{([^}]+)\}', tex):
        cited.update(k.strip() for k in group.split(','))
    entries = bib_entries((SOURCE / 'references.bib').read_text())
    entries.update(bib_entries((DEST / 'additional_references.bib').read_text()))
    assert not cited - entries.keys(), cited - entries.keys()
    (DEST / 'references.bib').write_text('\n\n'.join(entries[k] for k in sorted(cited)) + '\n')
    copied = []
    for name in ['ieeeconf.cls', 'IEEEtran.bst', 'figures/setup_background_removed.png',
                 'figures/route_selection.pdf']:
        target = DEST / name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(SOURCE / name, target)
        copied.append({'source': str(SOURCE / name), 'destination': name,
                       'sha256': hashlib.sha256(target.read_bytes()).hexdigest()})
    manifest = {'source_commit': commit, 'source_checkout_modified': False,
                'reused_assets': copied, 'cited_keys': sorted(cited)}
    (ROOT / 'audit/source_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'Assembled independent project with {len(cited)} references.')


if __name__ == '__main__':
    main()
