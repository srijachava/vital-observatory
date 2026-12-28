import unittest
import tempfile
from detector import *


class Tests(unittest.TestCase):
    def test_sequence(self):
        self.assertFalse(sequence(np.ones(99)).any())
        self.assertFalse(sequence(np.arange(100)<59).any())
        self.assertTrue(sequence(np.arange(100)<60).all())

    def test_window(self):
        case = demo().iloc[:3].copy()
        case.time_index = [0,5,11]
        case[VITALS[0]] = [2,4,8]
        x = features(case)
        self.assertEqual(x[VITALS[0]+'_avg'].tolist(), [2,3,8])
        self.assertEqual(x[VITALS[0]+'_rate'].tolist(), [0,2,4])

    def test_votes(self):
        result = combine(np.array([-.1,-.4,-.01]), np.array([.1,.1,-.01]))
        self.assertEqual(result['anomaly'].tolist(), [False, True, True])

    def test_split(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            run(demo().sample(frac=1,random_state=1), out)
            train = joblib.load(out/'models.joblib')['train_cases']
            test = pd.read_csv(out/'predictions.csv')
            self.assertFalse(set(train).intersection(test.caseid))
            self.assertEqual(len(test),900)
            self.assertTrue(test[test.time_index.between(130,209)].anomaly.all())
