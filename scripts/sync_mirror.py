"""Refresh reviewed data only. Never execute scripts from the downloaded checkout."""
import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = 'https://codeberg.org/Helium314/aosp-dictionaries'
RAW = UPSTREAM + '/raw/branch/main/'
MIRROR = 'https://raw.githubusercontent.com/GPLaider/keliboard-dictionaries/main/'


def digest(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def catalog(text, prefix):
    rows = {}
    for line in text.splitlines():
        if not line.startswith('| ') or '.dict)' not in line:
            continue
        parts = line.split('|')
        url = parts[2].split('](')[1].split(')')[0]
        key = url.removeprefix(prefix)
        if key in rows:
            raise ValueError(f'Duplicate dictionary: {key}')
        rows[key] = parts
    return rows


def sync(src, root=ROOT):
    def git(*args):
        return subprocess.check_output(['git', '-C', src, *args], text=True).strip()
    rev = git('rev-parse', 'HEAD')
    if git('status', '--porcelain') or any(p.is_symlink() for p in src.rglob('*')):
        raise ValueError('Expected a clean checkout without symlinks')
    inventory = root / 'UPSTREAM_INVENTORY.json'
    meta = json.loads(inventory.read_text())
    previous = meta['upstream_commit']
    readme = (root / 'README.md').read_text()
    upstream = catalog((src / 'README.md').read_text(), RAW)
    local = catalog(readme.replace(RAW, MIRROR), MIRROR)
    if upstream.keys() != local.keys():
        raise ValueError('Catalog membership changed. Review new or removed entries and licenses.')
    updates = []
    for item in meta['files']:
        path = item['path']
        raw = src / path
        target = root / (path + '.gz' if path.endswith('.combined') else path)
        if digest(target) != item['sha256']:
            raise ValueError(f'Local checksum mismatch: {path}')
        sha = digest(raw)
        if sha != item['sha256']:
            if raw.suffix not in ('.dict', '.combined') or not raw.stat().st_size:
                raise ValueError(f'Review changed license, source or build input: {path}')
            updates.append((raw, target, sha))
        if path.endswith('.dict'):
            before, after = local[path], upstream[path]
            if before[7:] != after[7:] or not all(re.fullmatch(r'[ 0-9,-]+', v) for v in after[5:7]):
                raise ValueError(f'Review license or metadata: {path}')
            old = '|'.join(before).replace(RAW, MIRROR)
            before[5:7] = after[5:7]
            readme = readme.replace(old, '|'.join(before))
        item.update(upstream_commit=rev, upstream_raw_url=f'{UPSTREAM}/raw/commit/{rev}/{path}',
                    sha256=sha, size_bytes=raw.stat().st_size)
    changed = {str(p.relative_to(src)).lower() for p, _, _ in updates}
    for path in changed:
        other = (path.replace('dictionaries/', 'wordlists/').replace('.dict', '.combined')
                 if path.endswith('.dict') else path.replace('wordlists/', 'dictionaries/').replace('.combined', '.dict'))
        if other not in changed:
            raise ValueError(f'Review unpaired source or binary change: {path}')
    for raw, target, sha in updates:
        if target.suffix == '.gz':
            with raw.open('rb') as source, gzip.GzipFile(str(target), 'wb', mtime=0) as dest:
                shutil.copyfileobj(source, dest)
        else:
            shutil.copyfile(raw, target)
        if digest(target) != sha or target.stat().st_size >= 100 * 1024**2:
            raise ValueError(f'Verification failed: {target}')
    if rev != previous:
        meta['upstream_commit'] = rev
        inventory.write_text(json.dumps(meta, indent=2) + '\n')
        (root / 'README.md').write_text(readme.replace(previous, rev).replace('at '+previous[:7]+']', 'at '+rev[:7]+']'))
    print(f'{rev}: {len(updates)} updated files, {len(meta["files"])} verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('checkout', type=Path)
    sync(parser.parse_args().checkout.resolve())
