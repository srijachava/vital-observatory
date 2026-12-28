from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import re
import gzip
import argparse
import pandas as pd
from detector import VITALS

ROOT = Path("data/raw")


def fetch(tid):
    if not re.fullmatch('trks|[a-f0-9]{40}', tid):
        raise ValueError(tid)
    path = ROOT / (tid + '.csv')
    if not path.exists():
        tmp = path.with_suffix('.part')
        subprocess.run(['curl','--http1.1','--retry-all-errors','--retry','3','--max-time','90','-fsS',
                        'https://api.vitaldb.net/' + tid, '-o', str(tmp)], check=True)
        content = tmp.read_bytes()
        if content.startswith(bytes([31,139])):
            tmp.write_bytes(gzip.decompress(content))
        tmp.replace(path)
    return path


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--cases', type=int, default=10)
    n = parser.parse_args().cases
    ROOT.mkdir(parents=True, exist_ok=True)
    tracks = pd.read_csv(fetch('trks'))
    index = tracks[tracks.tname.isin(VITALS)].drop_duplicates(['caseid','tname'],keep=False).pivot(index='caseid',columns='tname',values='tid')
    index = index[VITALS].dropna()
    print(len(index),'eligible cases',flush=True)
    if not 2 <= n <= len(index):
        raise ValueError('Invalid case count')
    selected = index.head(n)
    print(selected.index.tolist(),flush=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, selected.values.flatten()))
    selected.to_csv('data/manifest.csv')

    from patients import refresh
    refresh()
