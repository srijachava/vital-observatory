import json
import unittest
from unittest.mock import patch
import pandas as pd
from backend.presentation import presentation
from test_insights import make_case


class PresentationTests(unittest.TestCase):
    def test_diagnostics_keep_full_counts_and_detector_identity(self):
        df = make_case(caseid=99999, n=1000)
        df.loc[123, 'anomaly'] = True
        df.loc[345:349, 'forest_score'] = -1
        df.loc[600:609, 'svm_score'] = -2
        df.loc[700:719, 'pattern'] = True
        df.loc[123, 'Solar8000/HR'] = 110
        df.loc[950:, 'finalized'] = False
        with patch('backend.presentation.fallback_audit', return_value=pd.DataFrame()):
            result = presentation(df, 99999)
        analysis = result['analysis']
        self.assertEqual(analysis['seconds'], 1000)
        self.assertEqual(analysis['pending'], 50)
        for method, expected in [('Hybrid',1),('Isolation Forest',5),('One-Class SVM',10),('Sequence',20)]:
            self.assertEqual(analysis['detectors'][method]['flags'], expected)
        self.assertIn(123, analysis['windows']['entire']['times'])
        self.assertLess(len(analysis['windows']['entire']['times']), 200)
        self.assertIn('HR', analysis['detectors']['Hybrid']['latest']['changes'])
        json.dumps(result, allow_nan=False)
