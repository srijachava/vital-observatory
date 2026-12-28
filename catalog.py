"""Full 196-parameter VitalDB intraoperative catalog, classifier, and presets."""
from __future__ import annotations

from pathlib import Path
import pandas as pd

from detector import VITALS

TRKS_PATH = Path('data/raw/trks.csv')
MANIFEST_PATH = Path('data/manifest.csv')

WAVEFORM_TRACKS: frozenset[str] = frozenset(
    {
        'SNUADC/ART',
        'SNUADC/CVP',
        'SNUADC/ECG_II',
        'SNUADC/ECG_V5',
        'SNUADC/FEM',
        'SNUADC/PLETH',
        'BIS/EEG1_WAV',
        'BIS/EEG2_WAV',
        'Primus/AWP',
        'Primus/CO2',
    }
)

CLINICAL_20: list[str] = list(VITALS) + [
    'Solar8000/PLETH_SPO2',
    'Solar8000/PLETH_HR',
    'Solar8000/NIBP_MBP',
    'BIS/BIS',
    'BIS/SQI',
    'BIS/EMG',
    'Primus/MAC',
    'Primus/PEEP_MBAR',
    'Primus/PIP_MBAR',
    'Primus/EXP_SEVO',
    'Orchestra/RFTN20_RATE',
]

CORE_SET = frozenset(VITALS)


def classify_domain(tname: str) -> str:
    """Assign a concise clinical domain label for any VitalDB intraoperative parameter."""
    device, name = tname.split('/', 1)
    if device == 'Orchestra':
        return 'Drug infusion'
    if device == 'BIS':
        return 'Anesthesia / EEG'
    if device == 'Invos':
        return 'Cerebral oximetry'
    if device in ('EV1000', 'Vigileo', 'CardioQ', 'Vigilance'):
        if 'BT_' in name:
            return 'Temperature'
        return 'Cardiac output'
    if device == 'FMS':
        return 'Fluid management'
    if device == 'SNUADC':
        return 'ECG / Waveform' if 'ECG' in name else 'Hemodynamic waveform'
    if name.startswith('ST_'):
        return 'ECG / ST segment'
    if 'TEMP' in name or name in ('BT', 'BT_PA'):
        return 'Temperature'
    if any(k in name for k in ('SPO2', 'FIO2', 'FEO2', 'ETCO2', 'INCO2', 'FIN2O', 'FEN2O', 'GAS2', 'SEVO', 'DES', 'MAC', 'CO2')):
        return 'Gas & anesthesia'
    if any(k in name for k in ('VENT_', 'PEEP', 'PIP', 'PPLAT', 'MAWP', 'COMPL', 'MV', 'TV', 'RR', 'SET_', 'FLOW_', 'AWP', 'PAMB')):
        return 'Ventilation'
    if any(k in name for k in ('HR', 'ART_', 'NIBP_', 'FEM_', 'PA_', 'CVP', 'ABP')):
        return 'Hemodynamics'
    return 'Other'


def signal_type(tname: str) -> str:
    return 'Waveform' if tname in WAVEFORM_TRACKS else 'Numeric'


def load_catalog(
    trks_path: Path = TRKS_PATH,
    manifest_path: Path = MANIFEST_PATH,
    extended_csv: Path = Path('data/extended_data.csv'),
) -> pd.DataFrame:
    """Build the full VitalDB parameter catalog with dataset & cohort coverage."""
    if not trks_path.exists():
        return pd.DataFrame(
            columns=[
                'Parameter',
                'Device',
                'Channel',
                'Type',
                'Domain',
                'Dataset cases',
                'Dataset %',
                'Cohort cases',
                'Status',
            ]
        )
    trks = pd.read_csv(trks_path, usecols=['caseid', 'tname'])
    total_cases = max(1, int(trks['caseid'].nunique()))
    ds_counts = trks.groupby('tname')['caseid'].nunique()

    cohort_ids: list[int] = []
    if manifest_path.exists():
        cohort_ids = pd.read_csv(manifest_path, usecols=['caseid'])['caseid'].astype(int).tolist()
    cohort_n = len(cohort_ids)
    cohort_counts = (
        trks[trks['caseid'].isin(cohort_ids)].groupby('tname')['caseid'].nunique()
        if cohort_ids
        else pd.Series(dtype=int)
    )

    extended_cols: set[str] = set()
    if extended_csv.exists():
        try:
            header = pd.read_csv(extended_csv, nrows=0)
            extended_cols = set(header.columns)
        except Exception:
            extended_cols = set()

    rows: list[dict[str, object]] = []
    for tname in sorted(ds_counts.index.tolist()):
        device, channel = tname.split('/', 1)
        s_type = signal_type(tname)
        ds_c = int(ds_counts[tname])
        ch_c = int(cohort_counts.get(tname, 0))
        if tname in CORE_SET:
            status = 'Active · Core 9'
        elif tname in extended_cols:
            status = 'Active · Extended'
        elif s_type == 'Waveform':
            status = 'Waveform (raw)'
        elif cohort_n > 0 and ch_c == cohort_n:
            status = 'Ready · Universal'
        elif ch_c > 0:
            status = 'Ready · Partial'
        else:
            status = 'Cohort absent'
        rows.append(
            {
                'Parameter': tname,
                'Device': device,
                'Channel': channel,
                'Type': s_type,
                'Domain': classify_domain(tname),
                'Dataset cases': ds_c,
                'Dataset %': round(ds_c / total_cases * 100.0, 1),
                'Cohort cases': f'{ch_c}/{cohort_n}' if cohort_n else f'{ch_c}',
                'cohort_count': ch_c,
                'Status': status,
            }
        )
    return pd.DataFrame(rows)


def preset_parameters(
    preset: str,
    trks_path: Path = TRKS_PATH,
    manifest_path: Path = MANIFEST_PATH,
) -> list[str]:
    """Return ordered parameter names for a named VitalDB expansion preset."""
    if preset == 'core9':
        return list(VITALS)
    if preset == 'clinical20':
        return list(CLINICAL_20)
    cat = load_catalog(trks_path, manifest_path)
    if cat.empty:
        raise ValueError(f'Missing track catalog at {trks_path}')
    cohort_n = len(pd.read_csv(manifest_path, usecols=['caseid'])) if manifest_path.exists() else 0
    numeric = cat[cat['Type'] == 'Numeric']
    if preset == 'universal52':
        return sorted(numeric[numeric['cohort_count'] == cohort_n]['Parameter'].tolist())
    if preset == 'cohort77':
        return sorted(numeric[numeric['cohort_count'] > 0]['Parameter'].tolist())
    raise ValueError(f'Unknown preset: {preset}')


def device_summary(catalog: pd.DataFrame) -> pd.DataFrame:
    """Aggregate parameter counts by device family and type."""
    if catalog.empty:
        return pd.DataFrame(columns=['Device', 'Total', 'Numeric', 'Waveform', 'Active', 'In cohort'])
    rows: list[dict[str, int | str]] = []
    for dev, grp in catalog.groupby('Device', sort=True):
        rows.append(
            {
                'Device': str(dev),
                'Total': len(grp),
                'Numeric': int((grp['Type'] == 'Numeric').sum()),
                'Waveform': int((grp['Type'] == 'Waveform').sum()),
                'Active': int(grp['Status'].str.startswith('Active').sum()),
                'In cohort': int((grp['cohort_count'] > 0).sum()),
            }
        )
    return pd.DataFrame(rows).sort_values('Total', ascending=False, ignore_index=True)
