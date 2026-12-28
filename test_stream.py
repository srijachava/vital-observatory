import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd
import numpy as np
from detector import demo,combine
from incremental import update
from stream import ingest


class StreamingTests(unittest.TestCase):
    def test_incremental(self):
        state = dict(test=[1],trained=[],recent=[])
        data = demo()
        self.assertTrue(update(state,data[data.caseid==2]))
        self.assertFalse(update(state,data[data.caseid==2]))
        with self.assertRaises(ValueError):
            update(state,data[data.caseid==1])
        self.assertTrue(update(state,data[data.caseid==3]))
        self.assertEqual(state['forest'].n_estimators,106)
        self.assertEqual(state['scaler'].n_samples_seen_,600)

    def test_sequence_crosses_batches(self):
        rows = demo().head(300)
        def fake(state,case,skip):
            t = case.time_index.to_numpy()[skip:]
            return np.where((t>=20)&(t<80),-.01,.1), np.full(len(t),.1)
        expected = combine(*fake(None,rows,0))
        with TemporaryDirectory() as tmp, patch('stream.score',fake):
            path = Path(tmp)/'test.parquet'
            for start,stop in [(0,65),(65,150),(150,230),(230,300),(230,300)]:
                ingest({'trained':[]},path,rows.iloc[start:stop],stop==300)
            result = pd.read_parquet(path)
            for k,v in expected.items():
                np.testing.assert_array_equal(result[k],v)
            self.assertTrue(result.finalized.all())
