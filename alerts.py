"""Case-local alert events. Input rows must be sorted by time_index."""
from detector import VITALS


def changes(df):
    values = df[VITALS]
    changed = values.ne(values.shift())
    changed.iloc[0] = False
    return changed


def describe(df, changed, i):
    fields = changed.columns[changed.iloc[i]]
    if i == 0:
        return 'First reading'
    if not len(fields):
        return 'No change from the previous reading'
    return ' · '.join(f"{c.split('/')[-1]} {df[c].iat[i-1]:g} → {df[c].iat[i]:g}" for c in fields)


def fresh_flags(flag, previous):
    if previous is None or len(flag) < len(previous):
        return []
    start = max(0,len(previous)-99)
    return [i for i in range(start,len(flag))
            if flag.iat[i] and (i >= len(previous) or not previous[i])]
