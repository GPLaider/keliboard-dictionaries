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


def order_bigrams(source, dest):
    # Keep original order within equal frequencies, including ties at the cutoff.
    group = []
    with source.open('rb') as stream, dest.open('wb') as out:
        def flush():
            out.writelines(sorted(group, key=lambda row: int(row.rsplit(b',f=', 1)[1])))
            group.clear()

        for line in stream:
            if line.lstrip().startswith(b'bigram='):
                group.append(line)
            else:
                flush()
                out.write(line)
        flush()


def check(source):
    binary = ROOT / source.parent.name.replace('wordlists', 'dictionaries') / (source.name.split('.')[0].lower() + '.dict')
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        raw = tmp / source.stem
        with gzip.open(source, 'rb') as stream, raw.open('wb') as out:
            shutil.copyfileobj(stream, out)
        modes = ('original', 'normalized')
        if binary.name == 'main_nn.dict':
            modes = ('original', 'ordered-bigrams')
        for mode in modes:
            text = raw
            if mode == 'normalized':
                text = tmp / 'normalized.combined'
                normalize(raw, text)
            elif mode == 'ordered-bigrams':
                text = tmp / 'ordered.combined'
                order_bigrams(raw, text)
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
