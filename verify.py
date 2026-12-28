import pandas as pd
import numpy as np
from detector import KEY, VITALS

data = pd.read_csv('Small_data.csv')
assert list(data) == KEY + VITALS
assert np.isfinite(data.values).all() and data[VITALS].ne(0).all().all()
assert data.time_index.eq(data.groupby('caseid').cumcount()).all()
assert set(data.caseid) == set(pd.read_csv('data/manifest.csv').caseid)
a,b = [pd.read_csv(f'outputs/{engine}/predictions.csv') for engine in ('spark','batch')]
pd.testing.assert_frame_equal(a[KEY+['pattern','anomaly']],b[KEY+['pattern','anomaly']])
assert not a.duplicated(KEY).any()
assert len(a.merge(data,on=KEY)) == len(a) == data.caseid.isin(a.caseid).sum()
print(len(data), len(a), a.anomaly.sum(), a.anomaly.mean())
