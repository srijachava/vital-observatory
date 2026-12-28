"""Download and prepare extended multi-device numeric VitalDB parameters.

Reuses data/raw/*.csv cache, writes extended outputs to data/extended_data.csv and
data/coverage_extended.csv without modifying Small_data.csv or breaking the core
9-channel Kafka/Spark replay pipeline.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from catalog import MANIFEST_PATH, TRKS_PATH, preset_parameters
from download import ROOT, fetch

EXT_CSV = Path('data/extended_data.csv')
EXT_COV = Path('data/coverage_extended.csv')
EXT_MANIFEST = Path('data/manifest_extended.csv')


def resample_track(path: Path, length: int) -> tuple[pd.Series, int]:
    """Bin a raw VitalDB track CSV into 1-second slots (last valid nonzero value)."""
    if not path.exists() or path.stat().st_size == 0:
        return pd.Series(np.nan, index=np.arange(length), dtype=float), 0
    df = pd.read_csv(path)
    if df.shape[1] < 2 or df.empty:
        return pd.Series(np.nan, index=np.arange(length), dtype=float), 0
    t = pd.to_numeric(df.iloc[:, 0], errors='coerce')
    v = pd.to_numeric(df.iloc[:, 1], errors='coerce')
    valid = t.notna() & v.notna() & (t >= 0) & (v != 0)
    if not valid.any():
        return pd.Series(np.nan, index=np.arange(length), dtype=float), 0
    sec = np.floor(t[valid].to_numpy()).astype(int)
    vals = v[valid].to_numpy(dtype=float)
    binned = pd.Series(vals, index=sec).groupby(level=0).last()
    aligned = binned.reindex(np.arange(length))
    observed = int(aligned.notna().sum())
    return aligned, observed


def build_extended(
    preset: str = 'cohort77',
    heldout_only: bool = False,
    workers: int = 6,
) -> tuple[Path, Path]:
    """Fetch missing numeric VitalDB tracks and prepare a 1 Hz wide CSV."""
    params = preset_parameters(preset)
    trks = pd.read_csv(TRKS_PATH)
    manifest = pd.read_csv(MANIFEST_PATH, usecols=['caseid'])
    case_ids = manifest['caseid'].astype(int).tolist()
    if heldout_only:
        inc_path = Path('outputs/incremental/predictions.csv')
        if inc_path.exists():
            heldout = sorted(int(x) for x in pd.read_csv(inc_path, usecols=['caseid'])['caseid'].unique())
            case_ids = [c for c in case_ids if c in heldout]

    sub = trks[trks['caseid'].isin(case_ids) & trks['tname'].isin(params)]
    # Drop duplicate (caseid, tname) ambiguities deterministically keeping first track.
    sub = sub.sort_values(['caseid', 'tname', 'tid']).drop_duplicates(['caseid', 'tname'], keep='first')
    missing = [tid for tid in sub['tid'].tolist() if not (ROOT / f'{tid}.csv').exists()]
    print(f'Preset={preset} | cases={len(case_ids)} | params={len(params)} | tracks={len(sub)} | to_download={len(missing)}', flush=True)

    if missing:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            done = 0
            for _ in pool.map(fetch, missing):
                done += 1
                if done % 25 == 0 or done == len(missing):
                    print(f'Downloaded {done}/{len(missing)} tracks', flush=True)

    # Determine per-case duration from existing Small_data.csv or coverage.csv.
    base_cov = pd.read_csv('data/coverage.csv').set_index('caseid')['seconds'].to_dict()
    case_frames: list[pd.DataFrame] = []
    cov_rows: list[dict[str, object]] = []
    for cid in case_ids:
        length = int(base_cov[cid])
        case_tracks = sub[sub['caseid'] == cid].set_index('tname')['tid'].to_dict()
        cols: dict[str, pd.Series] = {}
        cov_entry: dict[str, object] = {'caseid': cid, 'seconds': length}
        for p in params:
            tid = case_tracks.get(p)
            if tid is None:
                cols[p] = pd.Series(np.nan, index=np.arange(length), dtype=float)
                cov_entry[p] = 0
                continue
            aligned, obs = resample_track(ROOT / f'{tid}.csv', length)
            cols[p] = aligned.ffill().bfill()
            cov_entry[p] = obs
        frame = pd.DataFrame(cols)
        frame.insert(0, 'time_index', np.arange(length, dtype=int))
        frame.insert(0, 'caseid', cid)
        case_frames.append(frame)
        cov_rows.append(cov_entry)

    combined = pd.concat(case_frames, ignore_index=True)
    # Fill completely missing parameters within a case with global nonzero median (fallback 0).
    for p in params:
        if combined[p].isna().any():
            non_zero = combined[p][combined[p].notna() & (combined[p] != 0)]
            fill = float(non_zero.median()) if not non_zero.empty else 0.0
            combined[p] = combined[p].fillna(fill)

    EXT_CSV.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(EXT_CSV, index=False)
    pd.DataFrame(cov_rows).to_csv(EXT_COV, index=False)
    sub.pivot(index='caseid', columns='tname', values='tid').to_csv(EXT_MANIFEST)
    print(f'Saved {EXT_CSV} ({combined.shape[0]:,} rows × {combined.shape[1]} cols)', flush=True)
    print(f'Saved {EXT_COV}', flush=True)
    return EXT_CSV, EXT_COV


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Download and prepare extended VitalDB numeric parameters.')
    parser.add_argument(
        '--preset',
        choices=['core9', 'clinical20', 'universal52', 'cohort77'],
        default='cohort77',
    )
    parser.add_argument('--heldout-only', action='store_true')
    parser.add_argument('--workers', type=int, default=6)
    args = parser.parse_args()
    build_extended(preset=args.preset, heldout_only=args.heldout_only, workers=args.workers)
