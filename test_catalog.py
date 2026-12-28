import tempfile
import unittest
from pathlib import Path
import pandas as pd

from catalog import (
    classify_domain,
    device_summary,
    load_catalog,
    preset_parameters,
    signal_type,
)


class CatalogTests(unittest.TestCase):
    def _sample_files(self, tmp: Path) -> tuple[Path, Path]:
        trks = pd.DataFrame(
            [
                (1, 'Solar8000/HR', 'a' * 40),
                (2, 'Solar8000/HR', 'b' * 40),
                (1, 'Solar8000/PLETH_SPO2', 'c' * 40),
                (2, 'Solar8000/PLETH_SPO2', 'd' * 40),
                (1, 'BIS/BIS', 'e' * 40),
                (1, 'SNUADC/ECG_II', 'f' * 40),
                (3, 'Invos/SCO2_L', '0' * 40),
            ],
            columns=['caseid', 'tname', 'tid'],
        )
        manifest = pd.DataFrame({'caseid': [1, 2]})
        tp = tmp / 'trks.csv'
        mp = tmp / 'manifest.csv'
        trks.to_csv(tp, index=False)
        manifest.to_csv(mp, index=False)
        return tp, mp

    def test_classify_and_signal_type(self) -> None:
        self.assertEqual(signal_type('SNUADC/ECG_II'), 'Waveform')
        self.assertEqual(signal_type('Solar8000/PLETH_SPO2'), 'Numeric')
        self.assertEqual(classify_domain('Orchestra/RFTN20_RATE'), 'Drug infusion')
        self.assertEqual(classify_domain('BIS/BIS'), 'Anesthesia / EEG')
        self.assertEqual(classify_domain('Solar8000/ST_II'), 'ECG / ST segment')

    def test_load_catalog_and_presets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp, mp = self._sample_files(Path(td))
            cat = load_catalog(tp, mp, extended_csv=Path(td) / 'missing.csv')
            self.assertEqual(len(cat), 5)
            status = cat.set_index('Parameter')['Status'].to_dict()
            self.assertEqual(status['Solar8000/HR'], 'Active · Core 9')
            self.assertEqual(status['Solar8000/PLETH_SPO2'], 'Ready · Universal')
            self.assertEqual(status['BIS/BIS'], 'Ready · Partial')
            self.assertEqual(status['SNUADC/ECG_II'], 'Waveform (raw)')
            self.assertEqual(status['Invos/SCO2_L'], 'Cohort absent')

            self.assertEqual(preset_parameters('universal52', tp, mp), ['Solar8000/HR', 'Solar8000/PLETH_SPO2'])
            self.assertEqual(
                preset_parameters('cohort77', tp, mp),
                ['BIS/BIS', 'Solar8000/HR', 'Solar8000/PLETH_SPO2'],
            )
            summary = device_summary(cat)
            self.assertEqual(int(summary['Total'].sum()), 5)


if __name__ == '__main__':
    unittest.main()
