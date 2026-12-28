"""Keep only VitalDB's de-identified subject IDs for the selected cases."""
from pathlib import Path
from io import BytesIO
import subprocess
import pandas as pd

LOOKUP = Path('data/patients.csv')


def refresh():
    raw = subprocess.check_output(['curl','--compressed','-fsS','--retry','3',
                                   'https://api.vitaldb.net/cases'])
    cases = pd.read_csv('data/manifest.csv',usecols=['caseid'])
    ids = pd.read_csv(BytesIO(raw),usecols=['caseid','subjectid'])
    selected = cases.merge(ids,on='caseid',how='left',validate='one_to_one')
    if selected.subjectid.isna().any():
        raise ValueError('Missing VitalDB subject ID')
    tmp = LOOKUP.with_suffix('.tmp')
    selected.astype(int).to_csv(tmp,index=False)
    tmp.replace(LOOKUP)


def patient_ids():
    if not LOOKUP.exists():
        return {}
    return pd.read_csv(LOOKUP,index_col='caseid').subjectid.to_dict()


def identity(ids, case):
    return f"Patient ID {ids.get(case,'unavailable')} · Case ID {case}"


if __name__ == '__main__':
    refresh()
