"""Verify copied files against the source hashes recorded during export."""
import csv
import hashlib
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
snapshot = root/'snapshot_20260925/TERABOTICS'
manifest = root/'snapshot_20260925/audit/included.csv'
secret = re.compile(rb'olp_[A-Za-z0-9]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{24,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')
failures = []
count = 0
for row in csv.DictReader(manifest.open()):
    p = snapshot/row['source_relative_path']
    count += 1
    if not p.is_file():
        failures.append((str(p), 'missing')); continue
    data = p.read_bytes()
    if len(data) != int(row['bytes']) or hashlib.sha256(data).hexdigest() != row['sha256']:
        failures.append((str(p), 'hash_or_size_mismatch'))
    if secret.search(data): failures.append((str(p), 'credential_pattern'))
for path, reason in failures: print(reason, path)
print(f'Verified {count} snapshot files; failures: {len(failures)}')
raise SystemExit(bool(failures))
