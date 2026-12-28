import pandas as pd
import numpy as np
from download import ROOT, VITALS


def read_case(row):
    signals = {}
    for name in VITALS:
        df = pd.read_csv(ROOT / (row[name]+'.csv'))
        t = np.floor(df.Time).astype(int)
        values = pd.to_numeric(df[name],errors='coerce').replace([0,np.inf,-np.inf],np.nan)
        signals[name] = values.groupby(t).last()
    frame = pd.DataFrame(signals)
    return frame.reindex(range(0,frame.index.max()+1))


def prepare():
    manifest = pd.read_csv('data/manifest.csv',index_col='caseid')
    raw = pd.concat({i:read_case(row) for i,row in manifest.iterrows()},
                    names=['caseid','time_index'])
    counts = raw.groupby(level=0).count()
    counts.insert(0,'seconds',raw.groupby(level=0).size())
    counts.to_csv('data/coverage.csv')
    clean = raw.groupby(level=0).transform(lambda x:x.ffill().bfill()).fillna(raw.median())
    if not np.isfinite(clean.values).all():
        raise ValueError('No observations for a required signal')
    clean.to_csv('Small_data.csv',float_format='%.8g')
    print(counts.to_string(),len(clean))


if __name__ == '__main__':
    prepare()
