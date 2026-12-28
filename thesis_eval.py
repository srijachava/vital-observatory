"""Thesis-aligned evaluation, correlation audit, and Table 3.1 fallback analysis.

Implements the quantitative checks referenced in:
"Real-Time Anomaly Detection in Patient Vitals on Big Data Using Apache Spark"
(CBIT Hyderabad, 2024-2025):
  - Table 3.1 primary features, thesis importance scores, and alternate-channel fallbacks
  - Section 3.5.1 correlation filtering audit (|r| > 0.8)
  - Table 4.1 metrics (Precision, Recall, F1, ROC-AUC, PR-AUC) against transparent
    rule-based clinical reference labels (NOT clinician-adjudicated ground truth).
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

# Table 3.1 from thesis (p. 28)
THESIS_TABLE_3_1: list[dict[str, object]] = [
    {
        'feature': 'Solar8000/HR',
        'description': 'Heart rate (bpm)',
        'alternates': ['Solar8000/PLETH_HR', 'CardioQ/HR'],
        'importance': 0.064,
    },
    {
        'feature': 'Solar8000/ART_SBP',
        'description': 'Arterial systolic BP',
        'alternates': ['Solar8000/NIBP_SBP', 'Solar8000/FEM_SBP'],
        'importance': 0.054,
    },
    {
        'feature': 'Solar8000/ART_DBP',
        'description': 'Arterial diastolic BP',
        'alternates': ['Solar8000/NIBP_DBP', 'Solar8000/FEM_DBP'],
        'importance': 0.051,
    },
    {
        'feature': 'Solar8000/ART_MBP',
        'description': 'Mean arterial BP',
        'alternates': ['Solar8000/NIBP_MBP', 'Solar8000/FEM_MBP'],
        'importance': 0.053,
    },
    {
        'feature': 'Solar8000/BT',
        'description': 'Body temperature',
        'alternates': ['Vigilance/BT_PA'],
        'importance': 0.052,
    },
    {
        'feature': 'Solar8000/FEO2',
        'description': 'Expired O2 fraction',
        'alternates': ['Primus/FEO2'],
        'importance': 0.048,
    },
    {
        'feature': 'Solar8000/FIO2',
        'description': 'Inspired O2 fraction',
        'alternates': ['Primus/FIO2', 'Solar8000/VENT_SET_FIO2'],
        'importance': 0.056,
    },
    {
        'feature': 'Solar8000/ETCO2',
        'description': 'End-tidal CO2',
        'alternates': ['Primus/ETCO2'],
        'importance': 0.045,
    },
    {
        'feature': 'Solar8000/INCO2',
        'description': 'Inspired CO2',
        'alternates': ['Primus/INCO2'],
        'importance': 0.047,
    },
    {
        'feature': 'Solar8000/RR',
        'description': 'Respiratory rate',
        'alternates': ['Solar8000/RR_CO2', 'Primus/RR_CO2'],
        'importance': 0.049,
    },
]

# Values reported in Thesis Table 4.1 (p. 48) for transparent comparison.
THESIS_TABLE_4_1: list[dict[str, float | str]] = [
    {'Model': 'Isolation Forest', 'Precision': 0.88, 'Recall': 0.87, 'F1': 0.87, 'ROC AUC': 0.85, 'PR AUC': 0.87},
    {'Model': 'One-Class SVM', 'Precision': 0.86, 'Recall': 0.82, 'F1': 0.84, 'ROC AUC': 0.82, 'PR AUC': 0.83},
    {'Model': 'Hybrid', 'Precision': 0.95, 'Recall': 0.94, 'F1': 0.94, 'ROC AUC': 0.95, 'PR AUC': 0.96},
]

# Transparent intraoperative rule thresholds used to synthesize reference labels
# (replaces missing GCS Rule-Based_Anomaly_Labels.csv; NOT clinician ground truth).
CLINICAL_RULES: dict[str, tuple[float | None, float | None, str]] = {
    'Solar8000/HR': (45.0, 120.0, 'Bradycardia (<45) / Tachycardia (>120 bpm)'),
    'Solar8000/ART_SBP': (80.0, 180.0, 'Extreme SBP (<80 or >180 mmHg)'),
    'Solar8000/ART_DBP': (40.0, 110.0, 'Extreme DBP (<40 or >110 mmHg)'),
    'Solar8000/ART_MBP': (60.0, 130.0, 'Hypotension (<60) / Hypertension (>130 mmHg)'),
    'Solar8000/BT': (34.5, 38.5, 'Hypothermia (<34.5) / Fever (>38.5 °C)'),
    'Solar8000/RR': (6.0, 30.0, 'Bradypnea (<6) / Tachypnea (>30 br/min)'),
    'Solar8000/ETCO2': (22.0, 50.0, 'Hypocapnia (<22) / Hypercapnia (>50 mmHg)'),
}


def rule_based_labels(df: pd.DataFrame) -> tuple[np.ndarray, pd.DataFrame]:
    """Generate transparent binary rule-based reference labels and per-rule hit counts.

    A row is labeled abnormal if any monitored signal falls outside CLINICAL_RULES bounds.
    """
    overall = np.zeros(len(df), dtype=bool)
    breakdown: list[dict[str, object]] = []
    for col, (lo, hi, desc) in CLINICAL_RULES.items():
        if col not in df.columns:
            continue
        vals = df[col].to_numpy(dtype=float)
        hit = np.zeros(len(df), dtype=bool)
        if lo is not None:
            hit |= vals < lo
        if hi is not None:
            hit |= vals > hi
        overall |= hit
        breakdown.append(
            {
                'Signal': col.split('/')[-1],
                'Rule': desc,
                'Flagged s': int(hit.sum()),
                'Rate %': round(float(hit.mean()) * 100.0, 2) if len(df) else 0.0,
            }
        )
    return overall, pd.DataFrame(breakdown)


def _safe_auc(fn, y_true: np.ndarray, scores: np.ndarray) -> float | None:
    if len(np.unique(y_true)) < 2 or not np.isfinite(scores).all():
        return None
    try:
        return round(float(fn(y_true, scores)), 3)
    except Exception:
        return None


def evaluate_models(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Compute Table 4.1 metrics (Precision, Recall, F1, ROC-AUC, PR-AUC) on predictions.

    Note: Higher anomaly score = more anomalous, so sklearn raw decision scores (lower =
    more anomalous) are negated for ROC-AUC and PR-AUC.
    """
    y_true, rule_df = rule_based_labels(df)
    y_int = y_true.astype(int)
    models = [
        ('Isolation Forest', (df['forest_score'] < 0).to_numpy(dtype=int), -df['forest_score'].to_numpy(dtype=float)),
        ('One-Class SVM', (df['svm_score'] < 0).to_numpy(dtype=int), -df['svm_score'].to_numpy(dtype=float)),
        ('Hybrid', df['anomaly'].to_numpy(dtype=int), -df['score'].to_numpy(dtype=float)),
    ]
    rows: list[dict[str, object]] = []
    for name, y_pred, anom_score in models:
        rows.append(
            {
                'Model': name,
                'Precision': round(float(precision_score(y_int, y_pred, zero_division=0)), 3),
                'Recall': round(float(recall_score(y_int, y_pred, zero_division=0)), 3),
                'F1': round(float(f1_score(y_int, y_pred, zero_division=0)), 3),
                'ROC AUC': _safe_auc(roc_auc_score, y_int, anom_score),
                'PR AUC': _safe_auc(average_precision_score, y_int, anom_score),
                'Predicted flags': int(y_pred.sum()),
            }
        )
    summary = {
        'rows': len(df),
        'rule_positive': int(y_int.sum()),
        'rule_negative': int((1 - y_int).sum()),
    }
    return pd.DataFrame(rows), rule_df, summary


def correlation_audit(df: pd.DataFrame, columns: list[str], threshold: float = 0.8) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute Pearson correlation matrix and flag redundant pairs with |r| > threshold."""
    usable = [c for c in columns if c in df.columns and float(df[c].std() or 0) > 1e-12]
    if len(usable) < 2:
        return pd.DataFrame(), pd.DataFrame(columns=['Signal A', 'Signal B', 'r', 'Abs |r|'])
    corr = df[usable].corr(method='pearson')
    short_names = [c.split('/')[-1] for c in usable]
    corr.index = short_names
    corr.columns = short_names

    pairs: list[dict[str, object]] = []
    for i in range(len(short_names)):
        for j in range(i + 1, len(short_names)):
            r = float(corr.iat[i, j])
            if np.isfinite(r) and abs(r) > threshold:
                pairs.append(
                    {
                        'Signal A': short_names[i],
                        'Signal B': short_names[j],
                        'r': round(r, 3),
                        'Abs |r|': round(abs(r), 3),
                    }
                )
    pairs_df = pd.DataFrame(pairs)
    if not pairs_df.empty:
        pairs_df = pairs_df.sort_values('Abs |r|', ascending=False, ignore_index=True)
    return corr, pairs_df


def fallback_audit(
    caseid: int,
    core_cov_path: Path = Path('data/coverage.csv'),
    ext_cov_path: Path = Path('data/coverage_extended.csv'),
) -> pd.DataFrame:
    """Inspect Table 3.1 primary feature coverage and alternate-channel coverage for a case."""
    cov_sources: list[pd.DataFrame] = []
    for p in (ext_cov_path, core_cov_path):
        if p.exists():
            try:
                cov_sources.append(pd.read_csv(p).set_index('caseid'))
            except Exception:
                pass
    if not cov_sources:
        return pd.DataFrame()

    seconds = 0.0
    for src in cov_sources:
        if caseid in src.index and 'seconds' in src.columns:
            seconds = float(src.loc[caseid, 'seconds'])
            break
    if seconds <= 0:
        return pd.DataFrame()

    def get_pct(col: str) -> float | None:
        for src in cov_sources:
            if caseid in src.index and col in src.columns and pd.notna(src.loc[caseid, col]):
                return float(src.loc[caseid, col]) / seconds * 100.0
        return None

    rows: list[dict[str, object]] = []
    for item in THESIS_TABLE_3_1:
        feat = str(item['feature'])
        alts: list[str] = list(item['alternates'])  # type: ignore[arg-type]
        primary_pct = get_pct(feat)
        best_alt_name = '—'
        best_alt_pct: float | None = None
        for alt in alts:
            ap = get_pct(alt)
            if ap is not None and (best_alt_pct is None or ap > best_alt_pct):
                best_alt_pct = ap
                best_alt_name = alt
        if feat == 'Solar8000/INCO2':
            status = 'Missing in Core 9'
        elif primary_pct is not None and primary_pct < 15.0 and best_alt_pct is not None and best_alt_pct > primary_pct:
            status = 'Fallback helps'
        elif primary_pct is not None and primary_pct >= 15.0:
            status = 'Primary OK'
        else:
            status = 'Sparse'
        rows.append(
            {
                'Thesis feature': feat,
                'Importance': item['importance'],
                'Primary %': round(primary_pct, 1) if primary_pct is not None else None,
                'Best downloaded alt.': best_alt_name,
                'Alt. %': round(best_alt_pct, 1) if best_alt_pct is not None else None,
                'Status': status,
            }
        )
    return pd.DataFrame(rows)


THESIS_AUDIT_NOTES: list[dict[str, str]] = [
    {
        'Area': 'Incremental scaler (Fig 4.6, p. 38)',
        'Status': 'Fixed in code',
        'Detail': 'Thesis snippet re-scaled features per patient and updated Isolation Forest trees on shifting coordinates; incremental.py locks a fixed scaler for IF and keeps unscaled history for One-Class SVM.',
    },
    {
        'Area': 'Feature INCO2 (Table 3.1, p. 28)',
        'Status': 'Gap noted',
        'Detail': 'Thesis Table 3.1 lists 10 features including Solar8000/INCO2 (0.047). Core 9 omitted INCO2; it is now available in data/extended_data.csv.',
    },
    {
        'Area': 'Ensemble rule (p. 33 vs p. 40)',
        'Status': 'Contradiction',
        'Detail': 'Section 3.8 / Fig 4.16 states strict IF AND SVM agreement, whereas Fig 4.8 uses weighted voting (votes ≥ 2 across IF, SVM, Sequence, or votes == 1 with mean score < −0.1).',
    },
    {
        'Area': 'Table 4.1 labels (p. 44, p. 48)',
        'Status': 'Missing artifact',
        'Detail': 'GCS bucket Fig 4.14 shows Rule-Based_Anomaly_Labels.csv, which is absent locally. Live metrics in this tab are computed against transparent rule-based reference thresholds instead.',
    },
    {
        'Area': 'Track count (Section 3.1, p. 24)',
        'Status': 'Minor erratum',
        'Detail': 'Thesis reports “over 557,000 tracks”; cached api.vitaldb.net/trks contains 486,449 tracks (486,451 in PhysioNet descriptor) across 6,388 cases and 196 parameters.',
    },
    {
        'Area': 'Report text & security (p. 42, 45–46)',
        'Status': 'Minor erratum',
        'Detail': 'Section 4.5 mentions “electricity load forecasting” (copy-paste typo), and Fig 4.15–4.16 expose a public IP (35.226.44.159:9092). Local repo binds strictly to loopback 127.0.0.1.',
    },
]
