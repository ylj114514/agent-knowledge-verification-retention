"""Capture an immutable next-phase baseline without model credentials."""

import argparse
import hashlib
import json
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def capture(version):
    if not version or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-_' for c in version):
        raise ValueError('Use a bounded experiment version name')
    out = ROOT / 'artifacts/research_next' / version
    out.mkdir(parents=True, exist_ok=False)
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
    mutable = {p for p in tracked if p and p.startswith(('src/', 'scripts/', 'tests/', 'docs/', 'prompts/', 'config/'))}
    paths = {ROOT / p for p in tracked if p and (ROOT / p).is_file()}
    for folder in ('data', 'models', 'artifacts'):
        paths.update(p for p in (ROOT / folder).rglob('*') if p.is_file()
                     and not p.is_relative_to(out) and p.suffix not in {'.pyc', '.log'})
    paths.discard(ROOT / 'config/model.json')
    snapshots = out / 'baseline_snapshots'
    snapshots.mkdir()
    db_rows = {}
    databases = {}
    for db_path in sorted((ROOT / 'runtime').glob('*.sqlite3')):
        target = snapshots / db_path.name
        with sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro', uri=True) as source:
            with sqlite3.connect(target) as destination:
                source.backup(destination)
            source.row_factory = sqlite3.Row
            for row in source.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
                table = row[0]
                identifier = '"' + table.replace('"', '""') + '"'
                db_rows[db_path.name + ':' + table] = sorted(hashlib.sha256(json.dumps(dict(r), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                    for r in source.execute('SELECT * FROM ' + identifier))
        databases[db_path.name] = {'path': target.relative_to(ROOT).as_posix(), 'sha256': digest(target)}
    source_copy = snapshots / 'code'
    for name in mutable:
        source = ROOT / name
        if source.is_file() and name != 'config/model.json':
            target = source_copy / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    manifest = {'version': version, 'created_at': datetime.now(timezone.utc).isoformat(),
        'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip(),
        'git_status': subprocess.check_output(['git', 'status', '--short'], cwd=ROOT).decode(),
        'files': {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(paths)},
        'mutable_source_paths': sorted(mutable), 'databases': databases, 'historical_rows': db_rows,
        'boundary': 'Code changes recorded separately; original data/indexes/results and all old DB rows retained. Credentials excluded.'}
    (out / 'baseline.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'version': version, 'files': len(paths), 'databases': len(databases),
                      'rows': {k: len(v) for k, v in db_rows.items()}}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', required=True)
    capture(parser.parse_args().version)
