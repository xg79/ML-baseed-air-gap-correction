"""Conservative source/artifact backup; raw data remain at the source.

Run with explicit source/destination. Copies original files unchanged, except
that credential-bearing files are excluded. Generates audit manifests.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from collections import Counter

SKIP_DIRS = {'.git', '.codex', '.agents', '__pycache__', 'node_modules',
             '.venv', 'venv', 'env', 'build', 'devel', 'install', 'logs',
             '.pytest_cache', '.mypy_cache', '.ruff_cache', '.cache',
             '.idea', '.vscode', 'external_photos', 'Photos'}
CODE = {'.py', '.md', '.txt', '.rst', '.tex', '.bib', '.cls', '.sty', '.bst',
        '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf', '.xml', '.launch',
        '.xacro', '.urdf', '.srdf', '.rviz', '.sh', '.bash', '.zsh', '.bat',
        '.ps1', '.cpp', '.cc', '.c', '.hpp', '.h', '.cmake', '.msg', '.srv',
        '.action', '.sdf', '.world', '.ui', '.qrc', '.pro', '.ts', '.js',
        '.css', '.html', '.ipynb', '.repos', '.desktop', '.rules', '.m', '.r'}
RAW = {'.npz', '.npy', '.pkl', '.pickle', '.h5', '.hdf5', '.mat', '.bag',
       '.db3', '.mcap', '.mp4', '.avi', '.mov', '.m4a', '.wav', '.mp3',
       '.zip', '.gz', '.tar', '.7z', '.rar', '.log', '.pcd', '.ply',
       '.pyc', '.pyo', '.so', '.o', '.a', '.exe', '.dll', '.xwd'}
SECRET = re.compile(rb'olp_[A-Za-z0-9]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{24,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')
ROOTS = {'hospital_airgap_gp', 'scripts', 'analysis', 'data', 'figure',
         'new_scan_check', '_airgap_review', 'xg', 'xg2',
         'table_scan', 'table_scan2', 'ICRA_video_handoff_20260919'}


def reason(path, rel):
    suffix = path.suffix.lower()
    parts = rel.parts
    low = str(rel).lower()
    name = path.name.lower()
    if path.is_symlink(): return 'symlink_not_followed'
    if name in {'.env', '.netrc', '.git-credentials'} or 'git_auth' in name or name.endswith('.pem'):
        return 'credential_or_auth_file'
    if suffix in RAW: return 'raw_array_recording_archive_or_generated_binary'
    if path.stat().st_size > 50 * 1024**2: return 'over_50MiB'
    patient = any(s in low for s in ['hospital_processed', 'hospital_data/', 'hospital_replay',
                                    'hospital_original_client', 'external_photos', 't065', 't067'])
    if patient and suffix not in CODE: return 'patient_linked_output'
    if suffix in {'.pt', '.pth', '.onnx', '.joblib', '.ckpt'}:
        if any(s in low for s in ['model', 'roi_detection', 'weight', 'checkpoint']): return None
        return 'unclassified_binary'
    if suffix in CODE or name in {'.gitignore', '.gitattributes', 'dockerfile', 'makefile', 'license', 'copying'}:
        if name in {'cmakelists.txt'}: return None
        if suffix == '.txt' and any(s in name for s in ['waveform', 'wrench', 'trajectory', 'raw', 'sample']):
            return 'possible_raw_text'
        return None
    if suffix in {'.json', '.csv', '.tsv'}:
        if path.stat().st_size > 2*1024**2: return 'large_tabular_or_json_data'
        if any(s in low for s in ['/traces/', '/surface', '/line_', 'human_session', 'per_scan', 'run_metadata', 'experiment_metadata']):
            return 'per_scan_trace_or_person_metadata'
        if parts[0].startswith('paper_icra') or any(s in low for s in ['/configs/', '/data_collection_templates/', 'amplitude_phase', 'online_severity', 'summary', 'metrics', 'kernel', 'model', 'candidate', 'config', 'angle_plan', 'parameters', 'calibration', 'requirements', 'package', 'settings', 'manifest', 'optimizer']):
            return None
        return 'unclassified_tabular_or_json_data'
    if suffix in {'.png', '.jpg', '.jpeg', '.pdf', '.svg', '.eps'}:
        if any(s in low for s in ['hospital', 'endoscope', 'patient', 'external_photo']) and parts[0] != 'hospital_airgap_gp':
            return 'possible_clinical_image'
        if parts[0].startswith('paper_icra'):
            if '/figures/' in low or '/figure' in low: return None
            return 'historical_render_or_review_asset'
        if parts[0] == 'hospital_airgap_gp' and not any(s in low for s in ['hospital', 'inspection', 'gp_outputs'] if s != 'hospital'):
            if any(s in low for s in ['predictive_loss_gp_v3/figures/', 'force_gp_v2/training/figures/', 'synthetic', 'kernel_optimization', 'rmse_by_route']): return None
        if parts[0] in {'figure', 'new_scan_check'}: return None
        if '/meshes/' in low or '/textures/' in low: return None
        return 'photo_or_unclassified_image'
    if suffix in {'.stl', '.dae', '.obj', '.mtl'} and '/src/' in low: return None
    return 'unclassified_file'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('source', type=Path)
    p.add_argument('destination', type=Path)
    args = p.parse_args()
    src = args.source.resolve()
    dst = args.destination.resolve()
    dst.mkdir(parents=True, exist_ok=True)
    records, omissions = [], []
    def walk(folder):
        for root, dirs, files in os.walk(folder, followlinks=False):
            root = Path(root)
            for d in list(dirs):
                if d in SKIP_DIRS or (root/d).is_symlink():
                    omissions.append([str((root/d).relative_to(src)), 'directory', 'environment_cache_nested_git_or_symlink'])
                    dirs.remove(d)
            for name in sorted(files):
                path = root/name
                rel = path.relative_to(src)
                why = reason(path, rel)
                size = path.lstat().st_size
                if why:
                    omissions.append([str(rel), size, why]); continue
                content = path.read_bytes()
                if SECRET.search(content):
                    omissions.append([str(rel), size, 'credential_pattern_detected']); continue
                target = dst/rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
                records.append([str(rel), size, hashlib.sha256(content).hexdigest()])
    for path in sorted(src.iterdir()):
        if path.is_dir():
            if path.name in ROOTS or path.name.startswith('paper_icra2027'):
                walk(path)
            else:
                omissions.append([path.name, 'directory', 'raw_campaign_or_out_of_snapshot_scope'])
        elif path.is_file():
            why = reason(path, Path(path.name))
            if not why and SECRET.search(path.read_bytes()): why = 'credential_pattern_detected'
            if why: omissions.append([path.name, path.stat().st_size, why])
            else:
                shutil.copy2(path, dst/path.name)
                records.append([path.name, path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest()])
    audit = dst.parent/'audit'
    audit.mkdir(exist_ok=True)
    for name, header, rows in [('included.csv', ['source_relative_path', 'bytes', 'sha256'], records),
                               ('excluded.csv', ['source_relative_path', 'bytes_or_directory', 'reason'], omissions)]:
        with (audit/name).open('w', newline='') as f:
            w = csv.writer(f); w.writerow(header); w.writerows(rows)
    summary = {'source': str(src), 'included_files': len(records),
               'included_bytes': sum(r[1] for r in records),
               'exclusion_reasons': dict(Counter(r[2] for r in omissions)),
               'note': 'Excluded directories are not individually indexed. Existing base-branch files are outside this snapshot manifest.'}
    (audit/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__': main()
