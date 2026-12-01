"""Project a feasible velocity interval through the next minute."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from .score import score
from .velocity import interval


def cone_states(day, lesion=False):
    size = 8
    low = sliding_window_view(day.low.to_numpy(float), size + 1)
    high = sliding_window_view(day.high.to_numpy(float), size + 1)
    old_low, old_high = low[:, :-1], high[:, :-1]
    lower, upper = interval(old_low, old_high)
    mult = np.arange(size, 0, -1)
    floor = old_low.max(axis=1) if lesion else (old_low + lower[:, None] * mult).max(axis=1)
    ceiling = old_high.min(axis=1) if lesion else (old_high + upper[:, None] * mult).min(axis=1)
    quiet = (lower <= 0) & (upper >= 0)
    above, below = low[:, -1] - ceiling, floor - high[:, -1]
    result = day.iloc[size:][['date','minute']].copy()
    result['lower'], result['upper'] = lower, upper
    result['min_price'], result['max_price'] = floor, ceiling
    result['quiet'] = quiet
    result['miss'] = np.maximum(above, below)
    result['state'] = (quiet & (above >= 4.5)).astype(int) - (quiet & (below >= 4.5)).astype(int)
    result['endpoint'] = np.sign(day.close.to_numpy()[size:] - day.close.to_numpy()[:-size]).astype(int)
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('source', type=Path)
    p.add_argument('directory', type=Path)
    args = p.parse_args()
    frame = pd.read_csv(args.source)
    for name, lesion in [('cone', False), ('flat', True)]:
        score(frame, args.directory/name, lambda day: cone_states(day, lesion))
