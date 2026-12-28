"""Persistent local alert receipts, scoped to replay, case and detector."""
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd
from alerts import changes, describe

DB = Path('outputs/alerts.sqlite3')


def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=10)
    db.execute("""CREATE TABLE IF NOT EXISTS incidents (
        replay TEXT, caseid INTEGER, patient TEXT, detector TEXT, second INTEGER,
        vitals TEXT, detected TEXT, acknowledged TEXT,
        PRIMARY KEY(replay,caseid,detector,second))""")
    return db


def sync(folder, ids, method, paths=None):
    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    with connect() as db:
        for p in (paths if paths is not None else folder.glob('*.parquet')):
            if not p.stem.isascii() or not p.stem.isdecimal():
                continue
            df = pd.read_parquet(p).reset_index(drop=True)
            flag = {'Hybrid':df.anomaly,'Isolation Forest':df.forest_score.lt(0),
                    'One-Class SVM':df.svm_score.lt(0),'Sequence':df.pattern}[method]
            changed = changes(df)
            # Final decisions only. Require three flagged seconds in ten,
            # merge flags until there has been a 60-second quiet interval.
            eligible = flag & df.get('finalized', pd.Series(True,index=df.index))
            hits = [int(i) for i in df.index[eligible]]
            groups = []
            for i in hits:
                if not groups or df.time_index.iat[i]-df.time_index.iat[groups[-1][-1]] > 60:
                    groups.append([])
                groups[-1].append(i)
            for group in groups:
                confirmed = next((j for k,j in enumerate(group) if k>=2 and
                                  df.time_index.iat[j]-df.time_index.iat[group[k-2]] <= 9),None)
                if confirmed is None:
                    continue
                db.execute('INSERT OR IGNORE INTO incidents VALUES (?,?,?,?,?,?,?,NULL)',
                    (str(folder),int(p.stem),str(ids.get(int(p.stem),'unavailable')),
                     method,int(df.time_index.iat[group[0]]),describe(df,changed,confirmed),now))



def history(folder, method):
    with connect() as db:
        return pd.read_sql_query('SELECT * FROM incidents WHERE replay=? AND detector=? ORDER BY detected DESC, second DESC',
                                 db,params=(str(folder),method))


def acknowledge(folder, case, method):
    # Acknowledge only alerts already present. Later events require a new acknowledgment.
    with connect() as db:
        db.execute('UPDATE incidents SET acknowledged=? WHERE replay=? AND caseid=? AND detector=? AND acknowledged IS NULL',
                   (datetime.now(timezone.utc).isoformat(timespec='seconds'),str(folder),int(case),method))
