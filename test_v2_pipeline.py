import unittest
import numpy as np
import pandas as pd

from detector import VITALS
from v2_pipeline import (
    V2_FEATURES_10,
    apply_fallbacks,
    build_features,
    filter_artifacts,
    fit_and_predict,
)


def make_multi_case(n: int = 40) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(11)
    frames = []
    cov_rows = []
    for cid in (1, 2, 3):
        cols: dict[str, object] = {
            'caseid': np.full(n, cid, dtype=int),
            'time_index': np.arange(n, dtype=int),
        }
        cov: dict[str, object] = {'caseid': cid, 'seconds': n}
        for col in V2_FEATURES_10:
            base = 75.0 if 'HR' in col else (120.0 if 'SBP' in col else (36.8 if 'BT' in col else 35.0))
            cols[col] = base + rng.normal(0.0, 1.0, size=n)
            cov[col] = int(0.5 * n)
        cols['Solar8000/NIBP_MBP'] = 92.0 + rng.normal(0.0, 1.0, size=n)
        cov['Solar8000/NIBP_MBP'] = int(0.6 * n)
        if cid == 3:
            cov['Solar8000/ART_MBP'] = 2  # 5% sparse -> triggers NIBP_MBP fallback
            cols['Solar8000/ART_MBP'] = np.full(n, -20.0)
        frames.append(pd.DataFrame(cols))
        cov_rows.append(cov)
    return pd.concat(frames, ignore_index=True), pd.DataFrame(cov_rows)


class V2PipelineTests(unittest.TestCase):
    def test_apply_fallbacks_substitutes_sparse_art_with_nibp(self) -> None:
        df, cov = make_multi_case()
        fb, logs = apply_fallbacks(df, cov, min_primary_pct=15.0)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]['caseid'], 3)
        self.assertEqual(logs[0]['fallback'], 'Solar8000/NIBP_MBP')
        c3 = fb[fb['caseid'] == 3]
        self.assertGreater(float(c3['Solar8000/ART_MBP'].mean()), 80.0)

    def test_filter_artifacts_replaces_out_of_bounds_values(self) -> None:
        df, _ = make_multi_case(20)
        df.loc[df['caseid'] == 1, 'Solar8000/ART_SBP'] = np.where(
            np.arange(20) < 3, -25.0, 120.0
        )
        cleaned, replaced = filter_artifacts(df, ['Solar8000/ART_SBP'])
        self.assertEqual(replaced, 3)
        self.assertGreaterEqual(float(cleaned['Solar8000/ART_SBP'].min()), 20.0)

    def test_build_features_and_fit_predict_keeps_split_clean(self) -> None:
        df, cov = make_multi_case(40)
        fb, _ = apply_fallbacks(df, cov)
        feat = build_features(fb[fb['caseid'] == 1], V2_FEATURES_10)
        self.assertEqual(feat.shape, (40, len(V2_FEATURES_10) * 4))
        pred, bundle = fit_and_predict(fb, V2_FEATURES_10, test_ids=[3], contamination=0.05, nu=0.05)
        self.assertEqual(sorted(pred['caseid'].unique().tolist()), [3])
        self.assertNotIn(3, bundle['train_cases'])
        self.assertEqual(len(pred), 40)


if __name__ == '__main__':
    unittest.main()
