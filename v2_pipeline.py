"""V2 ablation pipeline: INCO2 + Table 3.1 fallbacks + artifact filtering + calibration.

Never modifies Small_data.csv, outputs/incremental/*, or the Kafka/Spark replay pipeline.
Reuses the exact held-out split from outputs/incremental/model.joblib for strict
apples-to-apples comparison on identical reference labels.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler
from sklearn.svm import OneClassSVM

from catalog import CLINICAL_20
from detector import KEY, VITALS, combine
from insights import PLAUSIBLE_BOUNDS
from thesis_eval import THESIS_TABLE_3_1, rule_based_labels

OUT_V2 = Path('outputs/v2')
EXT_CSV = Path('data/extended_data.csv')
EXT_COV = Path('data/coverage_extended.csv')
CORE_COV = Path('data/coverage.csv')
INC_MODEL = Path('outputs/incremental/model.joblib')
INC_PRED = Path('outputs/incremental/predictions.csv')

V2_FEATURES_10: list[str] = list(VITALS) + ['Solar8000/INCO2']

# Extended plausible bounds for Clinical 20 extras.
EXT_BOUNDS: dict[str, tuple[float, float]] = {
    **PLAUSIBLE_BOUNDS,
    'Solar8000/INCO2': (0.0, 20.0),
    'Solar8000/PLETH_SPO2': (40.0, 100.0),
    'Solar8000/PLETH_HR': (20.0, 250.0),
    'Solar8000/NIBP_MBP': (15.0, 220.0),
    'BIS/BIS': (0.0, 100.0),
    'BIS/SQI': (0.0, 100.0),
    'BIS/EMG': (0.0, 100.0),
    'Primus/MAC': (0.0, 5.0),
    'Primus/PEEP_MBAR': (0.0, 30.0),
    'Primus/PIP_MBAR': (0.0, 60.0),
    'Primus/EXP_SEVO': (0.0, 10.0),
    'Orchestra/RFTN20_RATE': (0.0, 200.0),
}


def build_features(case: pd.DataFrame, feature_cols: list[str]) -> pd.DataFrame:
    """Compute raw + diff + 5s rolling mean/std features for any list of columns."""
    raw = case[feature_cols]
    t = case['time_index'].to_numpy()
    start = np.searchsorted(t, t - 5)

    class Window(pd.api.indexers.BaseIndexer):
        def get_window_bounds(
            self,
            num_values: int = 0,
            min_periods: int | None = None,
            center: bool | None = None,
            closed: str | None = None,
            step: int | None = None,
        ) -> tuple[np.ndarray, np.ndarray]:
            return start, np.arange(1, num_values + 1)

    rolling = raw.rolling(Window(), min_periods=1)
    return pd.concat(
        [
            raw,
            raw.diff().add_suffix('_rate'),
            rolling.mean().add_suffix('_avg'),
            rolling.std().add_suffix('_std'),
        ],
        axis=1,
    ).fillna(0)


def apply_fallbacks(
    ext_df: pd.DataFrame,
    ext_cov: pd.DataFrame,
    min_primary_pct: float = 15.0,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Replace sparse Table 3.1 primary channels with the best available alternate channel."""
    df = ext_df.copy()
    cov_idx = ext_cov.set_index('caseid')
    alt_map = {str(item['feature']): list(item['alternates']) for item in THESIS_TABLE_3_1}  # type: ignore[arg-type]
    logs: list[dict[str, Any]] = []

    for cid in sorted(int(x) for x in df['caseid'].unique()):
        if cid not in cov_idx.index:
            continue
        seconds = float(cov_idx.loc[cid, 'seconds'])
        if seconds <= 0:
            continue
        mask = df['caseid'] == cid
        for primary, alts in alt_map.items():
            if primary not in df.columns or primary not in cov_idx.columns:
                continue
            p_pct = float(cov_idx.loc[cid, primary]) / seconds * 100.0
            if p_pct >= min_primary_pct:
                continue
            best_alt = None
            best_pct = p_pct
            for alt in alts:
                if alt in df.columns and alt in cov_idx.columns:
                    a_pct = float(cov_idx.loc[cid, alt]) / seconds * 100.0
                    if a_pct > best_pct:
                        best_pct = a_pct
                        best_alt = alt
            if best_alt is not None:
                df.loc[mask, primary] = df.loc[mask, best_alt].to_numpy()
                logs.append(
                    {
                        'caseid': cid,
                        'primary': primary,
                        'primary_pct': round(p_pct, 1),
                        'fallback': best_alt,
                        'fallback_pct': round(best_pct, 1),
                        'gain_pct': round(best_pct - p_pct, 1),
                    }
                )
    return df, logs


def filter_artifacts(
    df: pd.DataFrame,
    columns: list[str],
    bounds: dict[str, tuple[float, float]] | None = None,
) -> tuple[pd.DataFrame, int]:
    """Replace out-of-range sensor artifacts within each case via ffill/bfill, then median fallback."""
    bmap = bounds or EXT_BOUNDS
    cleaned = df.copy()
    total_replaced = 0

    for col in columns:
        if col not in cleaned.columns or col not in bmap:
            continue
        lo, hi = bmap[col]
        valid_global = cleaned[col][(cleaned[col] >= lo) & (cleaned[col] <= hi)]
        fallback_median = float(valid_global.median()) if not valid_global.empty else float(cleaned[col].median())

        for cid in cleaned['caseid'].unique():
            mask = cleaned['caseid'] == cid
            s = cleaned.loc[mask, col].astype(float)
            bad = (s < lo) | (s > hi)
            if not bad.any():
                continue
            total_replaced += int(bad.sum())
            s = s.mask(bad, np.nan).ffill().bfill().fillna(fallback_median)
            cleaned.loc[mask, col] = s.to_numpy()
    return cleaned, total_replaced


def fit_and_predict(
    data: pd.DataFrame,
    feature_cols: list[str],
    test_ids: list[int],
    contamination: float = 0.01,
    nu: float = 0.005,
    gamma: float = 0.001,
    seed: int = 42,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Train IF + One-Class SVM on train_ids (exact complement of test_ids) and score test_ids."""
    all_ids = sorted(int(x) for x in data['caseid'].unique())
    train_ids = [c for c in all_ids if c not in set(test_ids)]
    cases = {int(c): g.sort_values('time_index').reset_index(drop=True) for c, g in data.groupby('caseid')}
    x_train = pd.concat([build_features(cases[c], feature_cols) for c in train_ids], ignore_index=True).to_numpy()

    scaler = StandardScaler().fit(x_train)
    z_train = scaler.transform(x_train)
    forest = IsolationForest(contamination=contamination, random_state=seed).fit(z_train)
    rng = np.random.default_rng(seed)
    sample_idx = rng.choice(len(z_train), min(10000, len(z_train)), replace=False)
    svm = OneClassSVM(nu=nu, gamma=gamma).fit(z_train[sample_idx])

    preds: list[pd.DataFrame] = []
    for c in test_ids:
        if c not in cases:
            continue
        case = cases[c]
        z_test = scaler.transform(build_features(case, feature_cols).to_numpy())
        out = combine(forest.decision_function(z_test), svm.decision_function(z_test))
        preds.append(case[KEY + feature_cols].assign(**out))

    bundle = {
        'scaler': scaler,
        'forest': forest,
        'svm': svm,
        'train_cases': train_ids,
        'test_cases': test_ids,
        'feature_cols': feature_cols,
        'contamination': contamination,
        'nu': nu,
    }
    return pd.concat(preds, ignore_index=True), bundle


def _score_against(pred_df: pd.DataFrame, y_true: np.ndarray, config_name: str, n_features: int) -> list[dict[str, Any]]:
    y_int = y_true.astype(int)
    rows: list[dict[str, Any]] = []
    for name, y_pred, anom_score in [
        ('Isolation Forest', (pred_df['forest_score'] < 0).to_numpy(dtype=int), -pred_df['forest_score'].to_numpy(dtype=float)),
        ('One-Class SVM', (pred_df['svm_score'] < 0).to_numpy(dtype=int), -pred_df['svm_score'].to_numpy(dtype=float)),
        ('Hybrid', pred_df['anomaly'].to_numpy(dtype=int), -pred_df['score'].to_numpy(dtype=float)),
    ]:
        roc = float(roc_auc_score(y_int, anom_score)) if len(np.unique(y_int)) > 1 else None
        pr = float(average_precision_score(y_int, anom_score)) if len(np.unique(y_int)) > 1 else None
        rows.append(
            {
                'Config': config_name,
                'Channels': n_features,
                'Model': name,
                'Precision': round(float(precision_score(y_int, y_pred, zero_division=0)), 3),
                'Recall': round(float(recall_score(y_int, y_pred, zero_division=0)), 3),
                'F1': round(float(f1_score(y_int, y_pred, zero_division=0)), 3),
                'ROC AUC': round(roc, 3) if roc is not None else None,
                'PR AUC': round(pr, 3) if pr is not None else None,
                'Flags': int(y_pred.sum()),
            }
        )
    return rows


def run_ablation() -> dict[str, Any]:
    """Run controlled V1 vs V2a vs V2b vs V2c vs V2d ablation on the identical held-out split."""
    if not EXT_CSV.exists() or not EXT_COV.exists():
        raise FileNotFoundError('Run `make extend` first to build data/extended_data.csv')
    inc_state = joblib.load(INC_MODEL)
    test_ids = sorted(int(c) for c in inc_state['test'])
    v1_pred = pd.read_csv(INC_PRED).sort_values(KEY).reset_index(drop=True)
    y_true, _ = rule_based_labels(v1_pred)

    ext_df = pd.read_csv(EXT_CSV).sort_values(KEY).reset_index(drop=True)
    ext_cov = pd.read_csv(EXT_COV)
    fb_df, fb_logs = apply_fallbacks(ext_df, ext_cov, min_primary_pct=15.0)
    clean_10_df, art_10_n = filter_artifacts(fb_df, V2_FEATURES_10)

    clin_cols = [c for c in CLINICAL_20 if c in fb_df.columns]
    if 'Solar8000/INCO2' in fb_df.columns and 'Solar8000/INCO2' not in clin_cols:
        clin_cols.append('Solar8000/INCO2')
    clean_clin_df, art_clin_n = filter_artifacts(fb_df, clin_cols)

    all_rows: list[dict[str, Any]] = []
    # V1 baseline (saved Core 9 predictions)
    all_rows.extend(_score_against(v1_pred, y_true, 'V1 · Core 9 (baseline)', len(VITALS)))

    # V2a: + INCO2 & Table 3.1 fallbacks (same conservative thresholds)
    pred_2a, _ = fit_and_predict(fb_df, V2_FEATURES_10, test_ids, contamination=0.01, nu=0.005)
    all_rows.extend(_score_against(pred_2a.sort_values(KEY), y_true, 'V2a · + INCO2 & fallback', len(V2_FEATURES_10)))

    # V2b: + artifact filtering (same conservative thresholds)
    pred_2b, _ = fit_and_predict(clean_10_df, V2_FEATURES_10, test_ids, contamination=0.01, nu=0.005)
    all_rows.extend(_score_against(pred_2b.sort_values(KEY), y_true, 'V2b · + Artifact filter', len(V2_FEATURES_10)))

    # V2c: + calibrated sensitivity (contamination=0.05, nu=0.05)
    pred_2c, bundle_2c = fit_and_predict(clean_10_df, V2_FEATURES_10, test_ids, contamination=0.05, nu=0.05)
    all_rows.extend(_score_against(pred_2c.sort_values(KEY), y_true, 'V2c · + Calibrated (5%)', len(V2_FEATURES_10)))

    # V2d: Clinical 20+ (SpO2, BIS, MAC, SEVO, PEEP, PIP, RFTN20, NIBP, INCO2) calibrated
    pred_2d, _ = fit_and_predict(clean_clin_df, clin_cols, test_ids, contamination=0.05, nu=0.05)
    all_rows.extend(_score_against(pred_2d.sort_values(KEY), y_true, 'V2d · Clinical 21 (5%)', len(clin_cols)))

    # V2e: High-recall operating point (contamination=0.10, nu=0.10) on clean 10-feature fallback
    pred_2e, _ = fit_and_predict(clean_10_df, V2_FEATURES_10, test_ids, contamination=0.10, nu=0.10)
    all_rows.extend(_score_against(pred_2e.sort_values(KEY), y_true, 'V2e · High-recall (10%)', len(V2_FEATURES_10)))

    summary_df = pd.DataFrame(all_rows)
    OUT_V2.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(OUT_V2 / 'ablation_summary.csv', index=False)
    pred_2c.to_csv(OUT_V2 / 'predictions_v2c.csv', index=False)
    joblib.dump(bundle_2c, OUT_V2 / 'model_v2c.joblib', compress=1)

    meta = {
        'test_cases': test_ids,
        'evaluated_rows': len(v1_pred),
        'rule_positive_rows': int(y_true.sum()),
        'artifacts_replaced_10ch': art_10_n,
        'artifacts_replaced_clinical': art_clin_n,
        'fallbacks': fb_logs,
        'clinical_channels': clin_cols,
    }
    (OUT_V2 / 'fallback_log.json').write_text(json.dumps(meta, indent=2))
    print(summary_df.to_string(index=False))
    print(f'\nSaved ablation artifacts to {OUT_V2}/')
    return meta


if __name__ == '__main__':
    run_ablation()
