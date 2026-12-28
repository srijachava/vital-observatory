"""Pure-Python diagnostic, episode, attribution, and data-quality helpers for VitalDB review.

All computations are descriptive context for unsupervised model outputs and never mutate
predictions or establish clinical causality.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd

from detector import VITALS

# Broad physiological plausibility bounds for flagging likely sensor/zeroing artifacts
# (e.g., arterial line flush or disconnected probe reading -20 mmHg).
PLAUSIBLE_BOUNDS: dict[str, tuple[float, float]] = {
    'Solar8000/HR': (20.0, 250.0),
    'Solar8000/ART_SBP': (20.0, 280.0),
    'Solar8000/ART_DBP': (10.0, 200.0),
    'Solar8000/ART_MBP': (15.0, 220.0),
    'Solar8000/BT': (28.0, 43.0),
    'Solar8000/RR': (2.0, 60.0),
    'Solar8000/FEO2': (5.0, 100.0),
    'Solar8000/FIO2': (15.0, 100.0),
    'Solar8000/ETCO2': (5.0, 100.0),
}


@dataclass(frozen=True)
class Episode:
    episode_id: int
    start_s: int
    end_s: int
    duration_s: int
    flagged_seconds: int
    peak_second: int
    peak_score: float
    agreement_rate: float
    status: str
    top_drivers: str


def _short(col: str) -> str:
    return col.split('/')[-1]


def channel_zscores(df: pd.DataFrame, index_pos: int, columns: list[str] | None = None) -> pd.DataFrame:
    """Return signed z-score deviation of each channel at row position index_pos vs full case.

    Uses full-case mean and sample std (falling back to 0 when std is zero/NaN).
    Results provide descriptive deviation context only.
    """
    cols = columns if columns is not None else list(VITALS)
    rows: list[dict[str, float | str]] = []
    for col in cols:
        series = df[col]
        mean = float(series.mean())
        std = float(series.std())
        val = float(series.iat[index_pos])
        prev = float(series.iat[index_pos - 1]) if index_pos > 0 else val
        z = (val - mean) / std if std > 1e-12 and np.isfinite(std) else 0.0
        rows.append(
            {
                'signal': _short(col),
                'column': col,
                'value': val,
                'previous': prev,
                'delta': val - prev,
                'case_mean': mean,
                'case_std': std if np.isfinite(std) else 0.0,
                'z_score': float(z) if np.isfinite(z) else 0.0,
                'abs_z': abs(float(z)) if np.isfinite(z) else 0.0,
            }
        )
    return pd.DataFrame(rows).sort_values('abs_z', ascending=False, ignore_index=True)


def group_episodes(
    df: pd.DataFrame,
    flag: pd.Series,
    score: pd.Series,
    max_gap: int = 5,
    live: bool = False,
) -> list[Episode]:
    """Cluster flagged seconds separated by at most max_gap seconds into reviewable episodes."""
    if len(df) == 0 or not bool(flag.any()):
        return []
    pos = np.flatnonzero(flag.to_numpy(dtype=bool))
    times = df['time_index'].to_numpy(dtype=int)
    scores = score.to_numpy(dtype=float)
    both_agree = ((df['forest_score'].to_numpy() < 0) & (df['svm_score'].to_numpy() < 0))
    finalized = (
        df['finalized'].to_numpy(dtype=bool)
        if (live and 'finalized' in df.columns)
        else np.ones(len(df), dtype=bool)
    )

    # Precompute case stats once for fast top-driver labeling.
    means = df[VITALS].mean().to_numpy(dtype=float)
    stds = df[VITALS].std().to_numpy(dtype=float)
    safe_stds = np.where((np.isfinite(stds)) & (stds > 1e-12), stds, np.nan)
    vals = df[VITALS].to_numpy(dtype=float)

    groups: list[np.ndarray] = []
    start = 0
    for idx in range(1, len(pos)):
        if times[pos[idx]] - times[pos[idx - 1]] > max_gap + 1:
            groups.append(pos[start:idx])
            start = idx
    groups.append(pos[start:])

    episodes: list[Episode] = []
    for eid, grp in enumerate(groups, 1):
        s_pos, e_pos = int(grp[0]), int(grp[-1])
        start_s, end_s = int(times[s_pos]), int(times[e_pos])
        # Most anomalous second is lowest decision score (or highest for sequence vote).
        grp_scores = scores[grp]
        if np.nanmin(grp_scores) < 0:
            peak_pos = int(grp[int(np.nanargmin(grp_scores))])
        else:
            peak_pos = int(grp[int(np.nanargmax(np.abs(grp_scores)))])
        z_vec = np.where(np.isfinite(safe_stds), (vals[peak_pos] - means) / safe_stds, 0.0)
        order = np.argsort(-np.abs(z_vec))[:2]
        top_drivers = ', '.join(f'{_short(VITALS[k])} {z_vec[k]:+.1f}σ' for k in order if abs(z_vec[k]) >= 0.5)
        if not top_drivers:
            top_drivers = 'Low univariate shift'
        status = 'Final' if bool(finalized[s_pos : e_pos + 1].all()) else 'Provisional'
        episodes.append(
            Episode(
                episode_id=eid,
                start_s=start_s,
                end_s=end_s,
                duration_s=end_s - start_s + 1,
                flagged_seconds=len(grp),
                peak_second=int(times[peak_pos]),
                peak_score=float(scores[peak_pos]),
                agreement_rate=float(both_agree[grp].mean()),
                status=status,
                top_drivers=top_drivers,
            )
        )
    return episodes


def detector_agreement(df: pd.DataFrame) -> dict[str, float | int]:
    """Compare Isolation Forest, One-Class SVM, Sequence, and Hybrid flags across a case."""
    n = len(df)
    if n == 0:
        return {
            'total_seconds': 0,
            'forest_flags': 0,
            'svm_flags': 0,
            'sequence_flags': 0,
            'hybrid_flags': 0,
            'both_if_svm': 0,
            'forest_only': 0,
            'svm_only': 0,
            'union_if_svm': 0,
            'jaccard_if_svm': 0.0,
            'forest_rate': 0.0,
            'svm_rate': 0.0,
            'sequence_rate': 0.0,
            'hybrid_rate': 0.0,
        }
    f_flag = (df['forest_score'] < 0).to_numpy(dtype=bool)
    s_flag = (df['svm_score'] < 0).to_numpy(dtype=bool)
    p_flag = df['pattern'].to_numpy(dtype=bool)
    h_flag = df['anomaly'].to_numpy(dtype=bool)
    both = int((f_flag & s_flag).sum())
    union = int((f_flag | s_flag).sum())
    return {
        'total_seconds': n,
        'forest_flags': int(f_flag.sum()),
        'svm_flags': int(s_flag.sum()),
        'sequence_flags': int(p_flag.sum()),
        'hybrid_flags': int(h_flag.sum()),
        'both_if_svm': both,
        'forest_only': int((f_flag & ~s_flag).sum()),
        'svm_only': int((s_flag & ~f_flag).sum()),
        'union_if_svm': union,
        'jaccard_if_svm': (both / union) if union > 0 else 0.0,
        'forest_rate': float(f_flag.mean()),
        'svm_rate': float(s_flag.mean()),
        'sequence_rate': float(p_flag.mean()),
        'hybrid_rate': float(h_flag.mean()),
    }


def signal_quality(
    df: pd.DataFrame,
    coverage_pct: dict[str, float] | None = None,
) -> pd.DataFrame:
    """Summarize raw coverage, flatline ratio, and out-of-range artifact seconds per channel."""
    cov = coverage_pct or {}
    n = len(df)
    rows: list[dict[str, float | int | str | None]] = []
    for col in VITALS:
        series = df[col]
        if n > 1:
            flat_share = float((series.eq(series.shift()).iloc[1:]).mean()) * 100.0
        else:
            flat_share = 0.0
        lo, hi = PLAUSIBLE_BOUNDS[col]
        artifact_mask = (series < lo) | (series > hi)
        artifact_n = int(artifact_mask.sum())
        artifact_pct = (artifact_n / n * 100.0) if n > 0 else 0.0
        observed = cov.get(col)
        if observed is not None and observed < 15.0:
            quality = 'Sparse source'
        elif artifact_pct >= 1.0:
            quality = 'Check artifacts'
        elif flat_share >= 92.0:
            quality = 'Mostly flat'
        else:
            quality = 'Nominal'
        rows.append(
            {
                'Signal': _short(col),
                'Observed %': round(observed, 1) if observed is not None else None,
                'Flatline %': round(flat_share, 1),
                'Out-of-range s': artifact_n,
                'Artifact %': round(artifact_pct, 2),
                'Min': round(float(series.min()), 2) if n else None,
                'Max': round(float(series.max()), 2) if n else None,
                'Bounds': f'{lo:g}–{hi:g}',
                'Status': quality,
            }
        )
    return pd.DataFrame(rows)


def cohort_summary(
    data: pd.DataFrame,
    ids: dict[int, int],
    coverage_map: dict[int, dict[str, float]] | None = None,
) -> pd.DataFrame:
    """Build a multi-case comparison summary table across all available cases."""
    cov_map = coverage_map or {}
    rows: list[dict[str, float | int | str]] = []
    for cid, grp in data.groupby('caseid', sort=True):
        cid_int = int(cid)
        grp_sorted = grp.sort_values('time_index').reset_index(drop=True)
        ag = detector_agreement(grp_sorted)
        qual = signal_quality(grp_sorted, cov_map.get(cid_int))
        sparse_channels = int((qual['Status'] == 'Sparse source').sum())
        artifact_total = int(qual['Out-of-range s'].sum())
        episodes = group_episodes(grp_sorted, grp_sorted['anomaly'], grp_sorted['score'])
        rows.append(
            {
                'Patient ID': ids.get(cid_int, 'unavailable'),
                'Case ID': cid_int,
                'Seconds': len(grp_sorted),
                'Hybrid flags': ag['hybrid_flags'],
                'Flag rate %': round(ag['hybrid_rate'] * 100.0, 2),
                'Episodes': len(episodes),
                'IF/SVM Jaccard': round(ag['jaccard_if_svm'], 2),
                'IF flags': ag['forest_flags'],
                'SVM flags': ag['svm_flags'],
                'Sparse ch.': sparse_channels,
                'Out-of-range s': artifact_total,
            }
        )
    return pd.DataFrame(rows)
