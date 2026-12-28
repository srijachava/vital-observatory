from pathlib import Path
import pandas as pd
from detector import KEY


def check(folder):
    expected = pd.read_csv('outputs/incremental/predictions.csv').sort_values(KEY).reset_index(drop=True)
    actual = pd.concat(pd.read_parquet(p) for p in folder.glob('*.parquet')).sort_values(KEY).reset_index(drop=True)
    assert actual.finalized.all()
    pd.testing.assert_frame_equal(expected,actual[expected.columns],check_dtype=False,atol=1e-8,rtol=1e-8)
    print('Verified',len(actual),'rows and',actual.anomaly.sum(),'flags')


if __name__ == '__main__':
    import sys
    check(Path(sys.argv[1]))
