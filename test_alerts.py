import unittest
import pandas as pd
from alerts import changes, describe, fresh_flags
from detector import demo, VITALS


class AlertTests(unittest.TestCase):
    def test_difference(self):
        df = demo().iloc[[0,0,0]].reset_index(drop=True)
        df[VITALS[0]] = [70,70,73]
        change = changes(df)
        self.assertEqual(change.any(axis=1).tolist(), [False,False,True])
        self.assertEqual(describe(df,change,2),'HR 70 → 73')

    def test_new_and_revised_flags(self):
        flags = pd.Series([False,True,True])
        self.assertEqual(fresh_flags(flags,None),[])
        self.assertEqual(fresh_flags(flags,[False,False]),[1,2])
        self.assertEqual(fresh_flags(flags,flags.tolist()),[])
