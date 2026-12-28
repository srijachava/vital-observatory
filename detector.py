"""Offline VitalDB-style anomaly detection."""
import argparse
from pathlib import Path
import random
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sklearn.svm import OneClassSVM

KEY = ['caseid', 'time_index']
VITALS = ['Solar8000/' + s for s in 'HR ART_SBP ART_DBP ART_MBP BT RR FEO2 FIO2 ETCO2'.split()]


def demo():
    rng = np.random.default_rng(42)
    frames = []
    for case in range(10):
        values = rng.normal([75,120,75,90,37,15,35,40,36],
                            [3,5,4,4,.2,1,2,2,2], (300,9))
        if case in (0,1,4):  # held-out cases for the seeded split
            values[130:210,:4] += 45
        frames.append(pd.DataFrame(values, columns=VITALS).assign(caseid=case,time_index=np.arange(300)))
    return pd.concat(frames, ignore_index=True)


def features(case):
    raw = case[VITALS]
    t = case.time_index.to_numpy()
    # Match Spark rangeBetween(-5, 0), even for irregular timestamps.
    start = np.searchsorted(t, t - 5)
    class Window(pd.api.indexers.BaseIndexer):
        def get_window_bounds(self, num_values=0, min_periods=None, center=None,
                              closed=None, step=None):
            return start, np.arange(1, num_values + 1)
    rolling = raw.rolling(Window(), min_periods=1)
    return pd.concat([raw, raw.diff().add_suffix('_rate'), rolling.mean().add_suffix('_avg'),
                      rolling.std().add_suffix('_std')], axis=1).fillna(0)


def sequence(flags):
    if len(flags) < 100:
        return np.zeros(len(flags), dtype=bool)
    window = np.ones(100, dtype=int)
    hits = np.convolve(flags, window, 'valid') >= 60
    return np.convolve(hits, window, 'full') > 0


def combine(a, b):
    pattern = sequence((a < 0) | (b < 0))
    votes = (a < 0).astype(int) + (b < 0) + pattern
    mean, low = (a + b) / 2, np.minimum(a,b)
    score = np.select([votes == 3, (votes == 2) & pattern, votes == 0],
                      [np.maximum(-1, 1.5 * low), low, np.maximum(a,b)], default=mean)
    return dict(forest_score=a, svm_score=b, pattern=pattern, score=score,
                anomaly=(votes >= 2) | ((votes == 1) & (mean < -.1)))


def run(data, out, prepared=False):
    def feature_frame(case):
        return case.drop(columns=KEY) if prepared else features(case)

    if not prepared:
        data = data[KEY + VITALS]
    data = data.apply(pd.to_numeric, errors='raise').sort_values(KEY)
    if data.duplicated(KEY).any() or not np.isfinite(data[KEY]).all().all():
        raise ValueError('Each caseid/time_index pair must be unique and finite')
    ids = data.caseid.unique().tolist()
    if len(ids) < 2:
        raise ValueError('Need at least two cases for separate training and testing')
    random.Random(42).shuffle(ids)
    train = ids[:int(.7 * len(ids))]
    cases = data.groupby('caseid')
    x = pd.concat([feature_frame(cases.get_group(i)) for i in train])
    scaler = StandardScaler().fit(x)
    z = scaler.transform(x)
    forest = IsolationForest(contamination=.01, random_state=42).fit(z)
    sample = np.random.default_rng(42).choice(len(z), min(10000,len(z)), replace=False)
    svm = OneClassSVM(nu=.005, gamma=.001).fit(z[sample])
    results = []
    for i in ids[len(train):]:
        case = cases.get_group(i)
        test = scaler.transform(feature_frame(case))
        results.append(case[KEY].assign(**combine(forest.decision_function(test),
                                                  svm.decision_function(test))))
    predictions = pd.concat(results)
    out.mkdir(parents=True, exist_ok=True)
    predictions.to_csv(out/'predictions.csv', index=False)
    flags = predictions.assign(forest=predictions.forest_score < 0, svm=predictions.svm_score < 0)
    summary = flags.groupby('caseid')[['forest','svm','pattern','anomaly']].mean()
    summary['case_flag'] = (summary.forest > .3) | (summary.svm > .3) | (summary.pattern > .2)
    summary.to_csv(out/'cases.csv')
    joblib.dump(dict(scaler=scaler, forest=forest, svm=svm, train_cases=train,
                     columns=list(x.columns)), out/'models.joblib')
    print(predictions.groupby('caseid').anomaly.agg(['size','sum','mean']))
    print('Saved to', out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--demo', action='store_true')
    source.add_argument('--csv', type=Path)
    args = parser.parse_args()
    if args.demo:
        print('Synthetic demonstration only')
        run(demo(), Path('outputs/demo'))
    else:
        run(pd.read_csv(args.csv), Path('outputs/batch'))
