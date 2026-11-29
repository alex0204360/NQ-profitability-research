"""Independently score the admitted transport cohort through the published stream."""

import argparse
from collections import defaultdict
import csv
from datetime import date, datetime, time, timedelta
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from experiments.local_warning.stream import NY, ReservoirWarning


FIELDS = ('open', 'high', 'low', 'close', 'volume')
MODELS = ('constant', 'feasibility', 'laplace', 'grid')
FIRST_DATE = date(2023, 10, 2)
LAST_DATE = date(2023, 11, 10)
MINUTE = timedelta(minutes=1)


def admitted_sessions(path):
    admission = json.loads(Path(__file__).with_name('admission.json').read_text())
    receipt = admission['contracts']['2023']['receipt']
    if not admission['passed']:
        raise ValueError('archive admission did not pass')
    if (
        path.stat().st_size != receipt['bytes']
        or hashlib.sha256(path.read_bytes()).hexdigest() != receipt['sha256']
    ):
        raise ValueError('CSV does not match the admitted archive receipt')

    period = (FIRST_DATE + timedelta(days=i) for i in range((LAST_DATE - FIRST_DATE).days + 1))
    dates = [day for day in period if day.weekday() < 5]
    bars = {day: {} for day in dates}
    defects = defaultdict(set)
    with path.open(newline='') as tape:
        reader = csv.DictReader(tape)
        schema = ['timestamp', 'rtype', 'publisher_id', 'instrument_id', *FIELDS, 'symbol']
        if reader.fieldnames != schema:
            raise ValueError('unexpected minute bar schema')
        for row in reader:
            if row['symbol'] != receipt['symbol']:
                continue
            utc = datetime.fromisoformat(row['timestamp'])
            if utc.utcoffset() != timedelta(0):
                raise ValueError('expected explicit UTC minute starts')
            stamp = utc.astimezone(NY)
            day = stamp.date()
            if day not in bars or not time(9, 30) <= stamp.time() < time(16):
                continue
            identity = ('instrument_id', 'rtype', 'publisher_id')
            if any(int(row[key]) != receipt[key] for key in identity):
                raise ValueError('unexpected contract identity, record type, or publisher')
            if stamp in bars[day]:
                defects[day].add('duplicate minute start')
            open_, high, low, close, volume = values = tuple(float(row[k]) for k in FIELDS)
            if not (
                all(map(math.isfinite, values))
                and all((4 * price).is_integer() for price in values[:4])
                and low <= min(open_, close) <= max(open_, close) <= high
                and volume >= 0 and volume.is_integer()
            ):
                defects[day].add('invalid OHLCV')
            bars[day][stamp] = values

    eligible = {}
    for day, session in bars.items():
        start = datetime.combine(day, time(9, 30), tzinfo=NY)
        expected = [start + i * MINUTE for i in range(390)]
        if session.keys() != set(expected):
            defects[day].add('does not have all 390 expected minute starts')
        if day not in defects:
            eligible[day.isoformat()] = [(stamp, session[stamp]) for stamp in expected]
    return eligible, {day.isoformat(): sorted(reasons) for day, reasons in defects.items()}


def stream_outcomes(sessions):
    brain = ReservoirWarning()
    output = {}
    total_resolved = 0
    for date_string, session in sessions.items():
        outcomes = []
        pending = None
        for stamp, bar in session:
            forecast = brain.update(stamp, *bar)
            if pending is not None:
                issued_bar, warning = pending
                assert stamp - issued_bar == MINUTE
                # The parent's scale is positive, so the unscaled readout has the same sign.
                parent = brain.weights['readout'] @ [brain.stock, brain.forecast]
                reversal = bool(warning['forecast_pts'] * parent <= 0)
                reachable = warning['ratio'] <= 1.0
                assert not reversal or reachable
                assert (reachable, reversal) == brain.labels[-1][1:]
                expected_laplace = 0.5 * math.exp(-2 * warning['ratio']) if reachable else 0.0
                assert math.isclose(warning['laplace'], expected_laplace, rel_tol=1e-14)
                outcomes.append((warning, reachable, reversal))
            if forecast is not None:
                assert forecast['prior_n'] == total_resolved
            pending = (stamp, forecast) if forecast is not None else None
        assert pending is None
        assert len(brain.labels) == len(outcomes)
        total_resolved += len(outcomes)
        output[date_string] = outcomes
    return output


def measure(by_date, reachable_only):
    days = [
        [(warning, reversal) for warning, reachable, reversal in outcomes
         if reachable or not reachable_only]
        for outcomes in by_date.values()
    ]
    counts = np.array([len(day) for day in days])
    n = int(sum(counts))
    if not n:
        raise ValueError('the scoring subset contains no resolved outcomes')
    flips = sum(reversal for day in days for _, reversal in day)
    errors = {
        model: np.array([
            math.fsum((warning[model] - reversal) ** 2 for warning, reversal in day)
            for day in days
        ]) for model in MODELS
    }
    models = {
        model: {
            'brier': math.fsum(errors[model]) / n,
            'mean_probability': math.fsum(warning[model] for day in days for warning, _ in day) / n,
        } for model in MODELS
    }

    # Use the frozen random starts and calculate a bar-weighted difference inside each draw.
    n_days = len(days)
    rng = np.random.default_rng(604)
    starts = rng.integers(n_days, size=(10_000, math.ceil(n_days / 5)))
    blocks = ((starts[:, :, None] + np.arange(5)) % n_days).reshape(10_000, -1)[:, :n_days]
    draw_counts = counts[blocks].sum(axis=1)
    comparisons = {}
    for model in MODELS[:-1]:
        daily_difference = errors['grid'] - errors[model]
        with_data = draw_counts > 0
        draws = daily_difference[blocks].sum(axis=1)[with_data] / draw_counts[with_data]
        comparisons[model] = {
            'grid_minus_control': math.fsum(daily_difference) / n,
            'ci95': np.quantile(draws, [0.025, 0.975]).tolist(),
        }
    return {
        'n': n, 'dates_with_outcomes': int(np.count_nonzero(counts)), 'reversals': flips,
        'models': models, 'paired': comparisons,
    }


def verify(path):
    sessions, dropped = admitted_sessions(path)
    outcomes = stream_outcomes(sessions)
    all_bars = measure(outcomes, reachable_only=False)
    reachable = measure(outcomes, reachable_only=True)
    return {
        'dates': list(sessions), 'dropped': dropped, 'input_bars': 390 * len(sessions),
        'all': all_bars, 'reachable': reachable,
        'primary_supported': (
            reachable['dates_with_outcomes'] >= 20 and reachable['n'] >= 1_000
            and reachable['paired']['feasibility']['ci95'][1] < 0
        ),
    }


def compare(verified, published):
    coverage = published['coverage']
    assert verified['dates'] == [day for day, row in coverage.items() if row['eligible']]
    assert set(verified['dropped']) == {day for day, row in coverage.items() if not row['eligible']}
    assert verified['input_bars'] == sum(row['bars'] for row in coverage.values() if row['eligible'])
    assert verified['primary_supported'] == published['primary_passed']
    max_difference = 0.0
    for subset in ('all', 'reachable'):
        local = verified[subset]
        batch = published['subsets'][subset]
        assert (local['n'], local['reversals']) == (batch['n'], batch['reversals'])
        for model in MODELS:
            left = list(local['models'][model].values())
            right = [batch['models'][model][key] for key in local['models'][model]]
            if model != 'grid':
                left += [local['paired'][model]['grid_minus_control'], *local['paired'][model]['ci95']]
                right += [batch['paired'][model]['grid_minus_control'], *batch['paired'][model]['ci95']]
            np.testing.assert_allclose(left, right, rtol=1e-12, atol=1e-14)
            max_difference = max(max_difference, max(abs(a - b) for a, b in zip(left, right)))
    return max_difference


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv', type=Path)
    parser.add_argument('--results', type=Path, help='published aggregate results to verify')
    args = parser.parse_args()
    report = verify(args.csv)
    if args.results:
        report['max_abs_difference_from_published'] = compare(
            report, json.loads(args.results.read_text()),
        )
    print(json.dumps(report, indent=2, allow_nan=False))
