import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd
import alert_history as h


class HistoryTest(unittest.TestCase):
    def test_acknowledgment_preserves_history_and_new_alerts(self):
        with TemporaryDirectory() as tmp, patch.object(h,'DB',Path(tmp)/'alerts.sqlite'):
            with h.connect() as db:
                db.execute("INSERT INTO incidents VALUES ('r',10,'2175','Hybrid',3,'HR 70 → 90','now',NULL)")
            h.acknowledge('r',10,'Hybrid')
            self.assertTrue(h.history('r','Hybrid').acknowledged.notna().all())
            with h.connect() as db:
                db.execute("INSERT INTO incidents VALUES ('r',10,'2175','Hybrid',4,'HR 90 → 95','later',NULL)")
            rows=h.history('r','Hybrid')
            self.assertEqual(len(rows),2)
            self.assertEqual(rows.acknowledged.isna().sum(),1)

    def test_duplicate_copy_names_are_ignored(self):
        from detector import demo
        with TemporaryDirectory() as tmp, patch.object(h,'DB',Path(tmp)/'alerts.sqlite'):
            folder=Path(tmp)/'replay'
            folder.mkdir()
            df=demo().head(10).assign(anomaly=True,forest_score=-1.,svm_score=-1.,
                                      pattern=True,finalized=True)
            df.to_parquet(folder/'27.parquet',index=False)
            (folder/'27 2.parquet').write_text('duplicate copy')
            h.sync(folder,{27:5468},'Hybrid')
            rows=h.history(folder,'Hybrid')
            self.assertEqual(len(rows),1)
            self.assertEqual(rows.caseid.iloc[0],27)
