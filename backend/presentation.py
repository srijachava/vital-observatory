"""Build the same full-resolution diagnostics used by the Streamlit dashboard."""
from dataclasses import asdict
from pathlib import Path
import numpy as np
import pandas as pd
from alerts import changes, describe
from detector import VITALS
from insights import detector_agreement, group_episodes, signal_quality, channel_zscores
from thesis_eval import evaluate_models, correlation_audit, fallback_audit


def clean(value):
    """JSON conversion also maps nonfinite research metrics to null."""
    import json
    return json.loads(pd.Series([value]).to_json(orient='values'))[0]


def records(frame):
    import json
    return json.loads(frame.to_json(orient='records'))


def pack_window(frame, flags, scores, limit=130):
    if frame.empty:
        return {}
    # Preserve a uniform overview and the latest flagged positions.
    positions=np.unique(np.concatenate([np.linspace(0,len(frame)-1,min(limit,len(frame))).astype(int),
                                        np.flatnonzero(flags['Hybrid'].loc[frame.index].to_numpy())[-30:]]))
    sample=frame.iloc[positions]
    return dict(times=sample.time_index.astype(int).tolist(),flags=flags['Hybrid'].loc[sample.index].astype(bool).tolist(),
        values={c.split('/')[-1]:sample[c].astype(float).tolist() for c in VITALS},
        scores={k:series.loc[sample.index].astype(float).tolist() for k,series in scores.items()},
        detector_flags={k:series.loc[sample.index].astype(bool).tolist() for k,series in flags.items()})


def presentation(df, case):
    df=df.reset_index(drop=True)
    differences=changes(df)
    flags={'Hybrid':df.anomaly.astype(bool),'Isolation Forest':df.forest_score.lt(0),
           'One-Class SVM':df.svm_score.lt(0),'Sequence':df.pattern.astype(bool)}
    svm=df.svm_score
    svm_display=2*(svm-svm.min())/(svm.max()-svm.min())-1 if svm.max()>svm.min() else svm
    scores={'Hybrid':df.score,'Isolation Forest':df.forest_score,'One-Class SVM':svm_display,
            'Sequence':df.pattern.astype(float)}
    detectors={}
    pending=int((~df.finalized).sum()) if 'finalized' in df else 0
    for name,flag in flags.items():
        hits=df.index[flag]
        last=int(hits[-1]) if len(hits) else None
        episodes=group_episodes(df,flag,scores[name],live='finalized' in df)
        detectors[name]={'flags':int(flag.sum()),'rate':float(flag.mean()),
            'episodes':[asdict(e) for e in episodes[-100:]],'episode_count':len(episodes),
            'latest':None if last is None else {
                'second':int(df.time_index.iat[last]),'score':float(scores[name].iat[last]),
                'changes':describe(df,differences,last),
                'final':bool(df.finalized.iat[last]) if 'finalized' in df else True},
            'events':[{'Second':int(df.time_index.iat[i]),'Flag':True,
                       'Status':'Final' if 'finalized' not in df or df.finalized.iat[i] else 'Provisional',
                       'Before → after':describe(df,differences,int(i))} for i in hits[-100:][::-1]],
            'drivers':[] if last is None else records(channel_zscores(df,last))}
    coverage={}
    path=Path('data/coverage.csv')
    if path.exists():
        table=pd.read_csv(path).set_index('caseid')
        if case in table.index:
            row=table.loc[case]
            coverage={c:round(float(row[c])/max(float(row.seconds),1)*100,1) for c in VITALS}
    metrics,rules,_=evaluate_models(df)
    corr,pairs=correlation_audit(df,list(VITALS))
    recent=pack_window(df.tail(300),flags,scores,100)
    entire=pack_window(df,flags,scores,150)
    last=detectors['Hybrid']['latest']
    context=df[df.time_index.between(last['second']-100,last['second']+100)] if last else df.tail(300)
    agreement=detector_agreement(df)
    return dict(signal_windows=recent,analysis={
        'seconds':len(df),'pending':pending,'detectors':detectors,'agreement':agreement,
        'case_alert':agreement['forest_rate']>.3 or agreement['svm_rate']>.3 or agreement['sequence_rate']>.2,
        'coverage':{c.split('/')[-1]:v for c,v in coverage.items()},
        'quality':records(signal_quality(df,coverage)),
        'baselines':{c.split('/')[-1]:{'mean':float(df[c].mean()),
            'std':float(df[c].std()) if np.isfinite(df[c].std()) else 0.} for c in VITALS},
        'windows':{'entire':entire,'context':pack_window(context,flags,scores,100)},
        'changes':[{'Second':int(df.time_index.iat[i]),'Before → after':describe(df,differences,int(i))}
                   for i in df.index[differences.any(axis=1)][-100:][::-1]],
        'metrics':records(metrics),'rules':records(rules),'correlation':records(corr.reset_index()),
        'high_correlations':records(pairs),'fallback':records(fallback_audit(case))})
