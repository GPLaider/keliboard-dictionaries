import gzip
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from sync_mirror import MIRROR, RAW, sync


class SyncTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.src = Path(temp.name) / 'src'
        self.dest = Path(temp.name) / 'dest'
        self.src.mkdir()
        self.git('init', '-q')
        paths = ['dictionaries/main_x.dict', 'wordlists/main_X.combined', 'wordlists/main_X.source']
        for root, url in [(self.src, RAW), (self.dest, MIRROR)]:
            for path in paths:
                p = root / path
                p.parent.mkdir(exist_ok=True, parents=True)
                if root == self.dest and path.endswith('.combined'):
                    p.with_suffix('.combined.gz').write_bytes(gzip.compress(b'old'))
                else:
                    p.write_bytes(b'old')
            (root / 'README.md').write_text(f'| X | [main]({url}{paths[0]}) | | no | 3 | 2026-01-01 | CC BY |\n')
        meta = dict(upstream_commit='0'*40, files=[dict(path=p, sha256=hashlib.sha256(b'old').hexdigest()) for p in paths])
        (self.dest / 'UPSTREAM_INVENTORY.json').write_text(json.dumps(meta))
        self.binary = self.src / paths[0]
        self.binary.write_bytes(b'new')

    def git(self, *args):
        subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.org', *args], cwd=self.src, check=True)

    def run_sync(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')
        sync(self.src, self.dest)

    def test_pair(self):
        (self.src / 'wordlists/main_X.combined').write_bytes(b'new')
        self.run_sync()
        sync(self.src, self.dest)
        self.assertEqual((self.dest / 'dictionaries/main_x.dict').read_bytes(), b'new')

    def test_unpaired(self):
        with self.assertRaisesRegex(ValueError, 'unpaired'):
            self.run_sync()

    def test_changed_license(self):
        p = self.src / 'README.md'
        p.write_text(p.read_text().replace('CC BY', 'CC BY-NC'))
        with self.assertRaisesRegex(ValueError, 'license'):
            self.run_sync()
