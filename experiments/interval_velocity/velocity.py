"""Exact velocity bounds for a straight path threading consecutive OHLC ranges."""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def interval(low, high):
    """Last dimension runs oldest to newest; output is in points per bar."""
    length = low.shape[-1]
    i, j = np.triu_indices(length, 1)
    lower = ((low[..., j] - high[..., i]) / (j - i)).max(axis=-1)
    upper = ((high[..., j] - low[..., i]) / (j - i)).min(axis=-1)
    return lower, upper


def states(day, length=8):
    low = sliding_window_view(day.low.to_numpy(float), length)
    high = sliding_window_view(day.high.to_numpy(float), length)
    lower, upper = interval(low, high)
    speed = np.where(lower > 0, lower, np.minimum(0, upper))
    feasible = lower <= upper
    side = np.where(feasible & (np.abs(speed) * 12 >= 4.5), np.sign(speed), 0)
    result = day.iloc[length-1:][['date','minute']].copy()
    result['lower'] = lower
    result['upper'] = upper
    result['speed'] = np.where(feasible, speed, np.nan)
    result['state'] = side.astype(int)
    result['endpoint'] = np.sign(day.close.to_numpy()[length-1:] -
                                 day.close.to_numpy()[:1-length]).astype(int)
    return result
