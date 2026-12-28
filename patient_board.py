"""Summary cards derived from each patient's latest replay snapshot."""
from html import escape
from pathlib import Path
import time
import pandas as pd
from alerts import changes, describe


def render_board(folder: Path, ids: dict, method: str, pending=None) -> str:
    cards = []
    pending = pending or {}
    for case, patient in ids.items():
        path = folder / f'{case}.parquet'
        title = f'Patient ID {patient}'
        if not path.exists():
            cards.append(f'<article class="patient-card"><strong>{title}</strong><p>Case {case} · Awaiting readings</p></article>')
            continue
        df = pd.read_parquet(path).reset_index(drop=True)
        flags = {'Hybrid':df.anomaly,'Isolation Forest':df.forest_score.lt(0),
                 'One-Class SVM':df.svm_score.lt(0),'Sequence':df.pattern}[method]
        changed = changes(df)
        indices = df.index[changed.any(axis=1)]
        latest = len(df)-1
        recent = bool(flags.tail(10).any())
        highlight = bool(changed.tail(10).any().any())
        status = f'{pending[case]} unacknowledged alerts' if case in pending else ('Recent anomaly acknowledged' if recent else 'No unacknowledged alerts')
        stream = 'Replay complete' if df.finalized.all() else ('Receiving' if time.time()-path.stat().st_mtime<12 else 'Waiting for data')
        text = describe(df,changed,int(indices[-1])) if len(indices) else 'No changes recorded'
        when = f'{int(df.time_index.iat[indices[-1]])} s' if len(indices) else '—'
        provisional = ' · Provisional' if not df.finalized.tail(10).all() else ''
        training = 'Training-data replay' if 'training_replay' in df and df.training_replay.iat[-1] else 'Held-out replay'
        cls = 'anomaly' if case in pending else 'changed' if highlight else ''
        cards.append(f"""<article class="patient-card {cls}">
          <div class="patient-card-top"><strong>{title}</strong><span>Case {case}</span></div>
          <div class="patient-card-status">{status}{provisional}</div>
          <p>{stream} · {int(df.time_index.iat[latest]):,} s received · {int(flags.sum())} total flags</p>
          <div class="patient-card-delta"><b>{'Vitals changed' if highlight else 'Last change'} · {when}</b><br>{escape(text)}</div>
          <small>{training}</small></article>""")
    return '<div class="patient-board">' + ''.join(cards) + '</div>'
