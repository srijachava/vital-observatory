import tempfile
import unittest
from pathlib import Path
import numpy as np
import pandas as pd

from detector import VITALS
from thesis_eval import (
    THESIS_TABLE_3_1,
    correlation_audit,
    evaluate_models,
    fallback_audit,
    rule_based_labels,
)


def make_eval_df(n: int = 40) -> pd.DataFrame:
    data = {
        'caseid': np.ones(n, dtype=int),
        'time_index': np.arange(n, dtype=int),
        'Solar8000/HR': np.full(n, 72.0),
        'Solar8000/ART_SBP': np.full(n, 120.0),
        'Solar8000/ART_DBP': np.full(n, 75.0),
        'Solar8000/ART_MBP': np.full(n, 90.0),
        'Solar8000/BT': np.full(n, 36.8),
        'Solar8000/RR': np.full(n, 14.0),
        'Solar8000/FEO2': np.full(n, 45.0),
        'Solar8000/FIO2': np.full(n, 50.0),
        'Solar8000/ETCO2': np.full(n, 36.0),
        'forest_score': np.full(n, 0.1),
        'svm_score': np.full(n, 0.2),
        'score': np.full(n, 0.2),
        'anomaly': np.zeros(n, dtype=bool),
    }
    return pd.DataFrame(data)


class ThesisEvalTests(unittest.TestCase):
    def test_table_3_1_has_10_features(self) -> None:
        self.assertEqual(len(THESIS_TABLE_3_1), 10)
        names = [x['feature'] for x in THESIS_TABLE_3_1]
        self.assertIn('Solar8000/INCO2', names)

    def test_rule_based_labels_and_metrics(self) -> None:
        df = make_eval_df(40)
        df.loc[10:19, 'Solar8000/ART_MBP'] = 50.0  # hypotension
        df.loc[10:17, 'forest_score'] = -0.2
        df.loc[10:19, 'svm_score'] = -0.3
        df.loc[10:19, 'score'] = -0.4
        df.loc[10:19, 'anomaly'] = True

        y_true, rules = rule_based_labels(df)
        self.assertEqual(int(y_true.sum()), 10)
        self.assertFalse(rules.empty)

        metrics, _, summary = evaluate_models(df)
        self.assertEqual(summary['rule_positive'], 10)
        hybrid = metrics[metrics['Model'] == 'Hybrid'].iloc[0]
        self.assertEqual(hybrid['Precision'], 1.0)
        self.assertEqual(hybrid['Recall'], 1.0)
        self.assertEqual(hybrid['F1'], 1.0)

    def test_correlation_audit_flags_high_r(self) -> None:
        df = make_eval_df(30)
        x = np.linspace(60, 100, 30)
        df['Solar8000/HR'] = x
        df['Solar8000/ART_SBP'] = 2.0 * x + 5.0
        df['Solar8000/BT'] = np.sin(x)
        corr, pairs = correlation_audit(df, VITALS, threshold=0.8)
        self.assertEqual(corr.shape[0], 3)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs.iloc[0]['Signal A'], 'HR')
        self.assertEqual(pairs.iloc[0]['Signal B'], 'ART_SBP')

    def test_fallback_audit_reads_alternate_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            core = Path(td) / 'core.csv'
            ext = Path(td) / 'ext.csv'
            pd.DataFrame({'caseid': [32], 'seconds': [1000], 'Solar8000/ART_MBP': [50]}).to_csv(core, index=False)
            pd.DataFrame({'caseid': [32], 'seconds': [1000], 'Solar8000/NIBP_MBP': [600], 'Solar8000/INCO2': [400]}).to_csv(ext, index=False)
            out = fallback_audit(32, core, ext)
            mbp = out[out['Thesis feature'] == 'Solar8000/ART_MBP'].iloc[0]
            inco2 = out[out['Thesis feature'] == 'Solar8000/INCO2'].iloc[0]
            self.assertEqual(mbp['Status'], 'Fallback helps')
            self.assertEqual(mbp['Alt. %'], 60.0)
            self.assertEqual(inco2['Status'], 'Missing in Core 9')


if __name__ == '__main__':
    unittest.main()
