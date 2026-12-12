"""Compare a dictionary with its source without changing the published files."""
import argparse
import filecmp
import gzip
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORD = re.compile(rb'\s*word=(.*?),\s*f=')


def normalize(source, dest):
    # Some older lists use spaces before frequency or give the same word
    # multiple weights. Keep the last complete entry including its children.
    last = {}
    with source.open('rb') as stream:
        for index, line in enumerate(stream):
            if match := WORD.match(line):
                last[match[1]] = index
    with source.open('rb') as stream, dest.open('wb') as out:
        keep = True
        for index, line in enumerate(stream):
            if match := WORD.match(line):
                keep = last[match[1]] == index
            if keep:
                out.write(line.replace(b', f=', b',f='))


def check(source):
    binary = ROOT / source.parent.name.replace('wordlists', 'dictionaries') / (source.name.split('.')[0].lower() + '.dict')
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        raw = tmp / source.stem
        with gzip.open(source, 'rb') as stream, raw.open('wb') as out:
            shutil.copyfileobj(stream, out)
        for mode in ('original', 'normalized'):
            text = raw
            if mode == 'normalized':
                text = tmp / 'normalized.combined'
                normalize(raw, text)
            rebuilt = tmp / (mode + '.dict')
            subprocess.run(['java', '-Xmx3g', '-jar', ROOT / 'dicttool_aosp.jar',
                            'makedict', '-s', text, '-d', rebuilt], check=True,
                           stdout=subprocess.DEVNULL)
            if filecmp.cmp(rebuilt, binary, shallow=False):
                return mode
    return 'different'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('sources', nargs='*', type=Path)
    failed = False
    for path in parser.parse_args().sources or sorted(ROOT.glob('*wordlists/*.combined.gz')):
        result = check(path)
        print(path.name, result, flush=True)
        failed |= result == 'different'
    raise SystemExit(int(failed))
