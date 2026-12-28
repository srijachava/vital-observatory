import unittest
import numpy as np
import pandas as pd

from detector import VITALS
from insights import (
    channel_zscores,
    cohort_summary,
    detector_agreement,
    group_episodes,
    signal_quality,
)


def make_case(caseid: int = 1, n: int = 40) -> pd.DataFrame:
    base = {
        'Solar8000/HR': 72.0,
        'Solar8000/ART_SBP': 120.0,
        'Solar8000/ART_DBP': 78.0,
        'Solar8000/ART_MBP': 92.0,
        'Solar8000/BT': 36.8,
        'Solar8000/RR': 14.0,
        'Solar8000/FEO2': 45.0,
        'Solar8000/FIO2': 50.0,
        'Solar8000/ETCO2': 36.0,
    }
    data = {'caseid': np.full(n, caseid, dtype=int), 'time_index': np.arange(n, dtype=int)}
    rng = np.random.default_rng(7 + caseid)
    for col, val in base.items():
        data[col] = val + rng.normal(0.0, 0.5, size=n)
    data['forest_score'] = np.full(n, 0.08)
    data['svm_score'] = np.full(n, 0.25)
    data['pattern'] = np.zeros(n, dtype=bool)
    data['score'] = np.full(n, 0.25)
    data['anomaly'] = np.zeros(n, dtype=bool)
    data['finalized'] = np.ones(n, dtype=bool)
    return pd.DataFrame(data)


class InsightsTests(unittest.TestCase):
    def test_group_episodes_bridges_short_gaps(self) -> None:
        df = make_case(n=50)
        df.loc[[5, 6, 9, 30, 31], 'anomaly'] = True
        df.loc[[5, 6, 9, 30, 31], 'forest_score'] = -0.15
        df.loc[[5, 6, 30], 'svm_score'] = -0.2
        df.loc[[5, 6, 9, 30, 31], 'score'] = [-0.15, -0.35, -0.10, -0.40, -0.20]
        df.loc[30:35, 'finalized'] = False
        df.loc[6, 'Solar8000/HR'] = 115.0

        eps = group_episodes(df, df['anomaly'], df['score'], max_gap=5, live=True)
        self.assertEqual(len(eps), 2)
        self.assertEqual((eps[0].start_s, eps[0].end_s, eps[0].flagged_seconds), (5, 9, 3))
        self.assertEqual(eps[0].peak_second, 6)
        self.assertEqual(eps[0].status, 'Final')
        self.assertIn('HR', eps[0].top_drivers)
        self.assertEqual((eps[1].start_s, eps[1].end_s, eps[1].status), (30, 31, 'Provisional'))

    def test_channel_zscores_ranks_largest_deviation_first(self) -> None:
        df = make_case(n=30)
        df.loc[15, 'Solar8000/ART_SBP'] = 165.0
        z_df = channel_zscores(df, 15)
        self.assertEqual(z_df.iloc[0]['signal'], 'ART_SBP')
        self.assertGreater(z_df.iloc[0]['z_score'], 3.0)

    def test_detector_agreement(self) -> None:
        df = make_case(n=10)
        df.loc[[0, 1, 2], 'forest_score'] = -0.1
        df.loc[[1, 2, 3], 'svm_score'] = -0.1
        df.loc[[1, 2], 'anomaly'] = True
        ag = detector_agreement(df)
        self.assertEqual(ag['forest_flags'], 3)
        self.assertEqual(ag['svm_flags'], 3)
        self.assertEqual(ag['both_if_svm'], 2)
        self.assertEqual(ag['forest_only'], 1)
        self.assertEqual(ag['svm_only'], 1)
        self.assertAlmostEqual(ag['jaccard_if_svm'], 0.5)

    def test_signal_quality_detects_artifacts_and_sparse_coverage(self) -> None:
        df = make_case(n=20)
        df.loc[[0, 1], 'Solar8000/ART_SBP'] = -20.0
        df[VITALS[4]] = 36.8  # constant flatline
        cov = {'Solar8000/ART_DBP': 5.2, 'Solar8000/HR': 60.0}
        q = signal_quality(df, cov)
        sbp = q[q['Signal'] == 'ART_SBP'].iloc[0]
        dbp = q[q['Signal'] == 'ART_DBP'].iloc[0]
        bt = q[q['Signal'] == 'BT'].iloc[0]
        self.assertEqual(sbp['Out-of-range s'], 2)
        self.assertEqual(sbp['Status'], 'Check artifacts')
        self.assertEqual(dbp['Status'], 'Sparse source')
        self.assertEqual(bt['Status'], 'Mostly flat')

    def test_cohort_summary_preserves_patient_identity(self) -> None:
        d1 = make_case(caseid=4, n=20)
        d2 = make_case(caseid=10, n=25)
        d2.loc[5:7, 'anomaly'] = True
        summary = cohort_summary(pd.concat([d1, d2], ignore_index=True), {4: 1903})
        self.assertEqual(summary['Patient ID'].tolist(), [1903, 'unavailable'])
        self.assertEqual(summary['Hybrid flags'].tolist(), [0, 3])
        self.assertEqual(summary['Episodes'].tolist(), [0, 1])


if __name__ == '__main__':
    unittest.main()
