"""Case-at-a-time updates and held-out replay evaluation."""
from pathlib import Path
import argparse
import random
import joblib
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import IsolationForest
from sklearn.svm import OneClassSVM
from detector import KEY, VITALS, features, combine

OUT = Path('outputs/incremental')
MODEL = OUT/'model.joblib'


def update(state, case):
    case = case.sort_values('time_index')
    if case.caseid.nunique() != 1 or case.time_index.duplicated().any():
        raise ValueError('Expected one case with unique timestamps')
    cid = int(case.caseid.iloc[0])
    if cid in state['test']:
        raise ValueError('Held-out case')
    if cid in state['trained'] or len(case) < 7:
        return False
    x = features(case).to_numpy()
    if not state['trained']:
        # Keep all old tree thresholds in one coordinate system.
        state['fixed'] = StandardScaler().fit(x)
        state['forest'] = IsolationForest(warm_start=True, contamination=.01, random_state=42)
        state['scaler'] = StandardScaler()
    else:
        state['forest'].n_estimators += max(1, len(x)//50)
    state['forest'].fit(state['fixed'].transform(x))
    scaler = state['scaler'].partial_fit(x)
    scaler.scale_ = np.maximum(.1, np.sqrt(scaler.var_))
    state['recent'] = (state['recent'] + [x])[-10:]
    pool = np.vstack(state['recent'])
    if len(pool) > 10000:
        pool = pool[np.random.default_rng(42).choice(len(pool),10000,replace=False)]
    state['svm'] = OneClassSVM(nu=.005, gamma=.001).fit(scaler.transform(pool))
    state['trained'].append(cid)
    return True


def score(state, case, skip=0):
    x = features(case).to_numpy()[skip:]
    return (state['forest'].decision_function(state['fixed'].transform(x)),
            state['svm'].decision_function(state['scaler'].transform(x)))


def train(path):
    data = pd.read_csv(path)[KEY+VITALS].sort_values(KEY)
    if not np.isfinite(data.values).all() or data.duplicated(KEY).any():
        raise ValueError('Use cleaned, unique records')
    OUT.mkdir(parents=True,exist_ok=True)
    ids = sorted(data.caseid.unique().tolist())
    random.Random(42).shuffle(ids)
    if len(ids)<2:
        raise ValueError('Need at least two cases')
    state = joblib.load(MODEL) if MODEL.exists() else dict(
        test=ids[int(.7*len(ids)):], trained=[], recent=[])
    for cid in ids:
        if cid not in state['test'] and update(state,data[data.caseid==cid]):
            tmp = MODEL.with_suffix('.tmp')
            joblib.dump(state,tmp,compress=1)
            tmp.replace(MODEL)
            print('Trained',cid,'trees',state['forest'].n_estimators,flush=True)
    results = []
    for cid in state['test']:
        case = data[data.caseid==cid]
        if len(case)>=10:
            results.append(case.assign(**combine(*score(state,case))))
    if results:
        df = pd.concat(results)
        df.to_csv(OUT/'predictions.csv',index=False)
        print(df.groupby('caseid').anomaly.agg(['size','sum','mean']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--csv',default='Small_data.csv')
    train(parser.parse_args().csv)
