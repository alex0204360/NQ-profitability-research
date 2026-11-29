"""Replay the frozen duration comparison on the registered MNQZ4 sessions."""

import argparse
from hashlib import md5, sha256
from heapq import heappop, heappush
from io import BytesIO
import json
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

from experiments.hold_work.downside import scales
from experiments.hold_work.duration import Duration
from experiments.hold_work.metrics import first_decisions
from experiments.hold_work.replay import COST, FIELDS, activations, replay, run_day, verify_brain
from experiments.hold_work.run_downside import roughness
from experiments.hold_work.run_matured import BLOCK_LENGTH, BOOTSTRAP_DRAWS, SEED, bootstrap_indexes

URL = ("https://www.kaggle.com/api/v1/datasets/download/brandenmorris/"
       "mnq-1m-q4-2022-q4-2025-ts-ohlcv-sym/mnq-1m%2Fmnq-q4-2024.csv?datasetVersionNumber=1")
BYTES = 7_648_205
MD5 = "87eecb03892d4c3954708864838e165c"
SHA256 = "faad2f3fffb8e19ef93e1866a5c7c9c1102a78f059fc4ba8846e5a13ea8a4308"
SYMBOL = "MNQZ4"
NY = "America/New_York"
MINUTE = pd.Timedelta(minutes=1)
DATES = pd.bdate_range("2024-10-01", "2024-11-25").strftime("%Y-%m-%d").tolist()
WARMUP = 20
PREDICTIONS = ["conditioned", "unconditional"]


def load_bars(cache):
    path = cache / "q4-2024.csv"
    downloading = not path.exists()
    if downloading:
        request = Request(URL, headers={"Range": f"bytes=0-{BYTES - 1}"})
        with urlopen(request, timeout=60) as response:
            raw = response.read()
    else:
        raw = path.read_bytes()

    size, file_md5 = len(raw), md5(raw, usedforsecurity=False).hexdigest()
    file_sha256 = sha256(raw).hexdigest()
    if (size, file_md5, file_sha256) != (BYTES, MD5, SHA256):
        raise ValueError("Q4 2024 CSV failed the pinned byte count or digest checks")
    receipt = dict(url=URL, bytes=size, md5=file_md5, sha256=file_sha256, symbol=SYMBOL,
                   publisher_id=1, rtype=33, observation_cross_checked=False)
    if downloading:
        cache.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    archive = pd.read_csv(BytesIO(raw))
    frame = archive.loc[archive.symbol.eq(SYMBOL)].copy()
    if (frame.empty or not frame.publisher_id.eq(1).all() or not frame.rtype.eq(33).all()
            or frame.instrument_id.isna().any() or frame.instrument_id.nunique() != 1):
        raise ValueError("MNQZ4 publisher, record type or instrument identity is invalid")
    if not frame.timestamp.str.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:00\+00:00").all():
        raise ValueError("MNQZ4 timestamps must be explicitly UTC on the minute grid")
    index = pd.DatetimeIndex(pd.to_datetime(frame.timestamp, utc=True))
    if not index.is_unique or not index.is_monotonic_increasing:
        raise ValueError("MNQZ4 timestamps must be unique and ordered")
    frame.index = index.tz_convert(NY)

    data = frame[FIELDS].to_numpy(dtype=float)
    ticks = data[:, :4] * 4
    volume = data[:, 4]
    if (not np.isfinite(data).all() or (ticks != np.rint(ticks)).any()
            or (volume < 0).any() or (volume != np.rint(volume)).any()
            or (frame.high < frame[["open", "close", "low"]].max(axis=1)).any()
            or (frame.low > frame[["open", "close"]].min(axis=1)).any()):
        raise ValueError("MNQZ4 OHLCV fails tick, price bound or integer volume checks")
    receipt.update(archive_rows=len(archive), source_rows=len(frame),
                   instrument_id=int(frame.instrument_id.iloc[0]))
    return frame[FIELDS], receipt


def session_coverage(frame):
    sessions, daily = {}, []
    for date in DATES:
        expected = pd.date_range(f"{date} 09:30", periods=390, freq="min", tz=NY)
        missing = expected.difference(frame.index)
        sessions[date] = frame.loc[expected.intersection(frame.index)]
        daily.append(dict(date=date, qualified_minutes=len(sessions[date]),
                          missing_minutes=[stamp.isoformat() for stamp in missing]))
    return sessions, daily


def build_decisions(sessions):
    verify_brain()
    tapes, traces = [], {0: [], 1: []}
    original_counts = {0: {}, 1: {}}
    for date, bars in sessions.items():
        encoded = activations(bars, "reservoir")
        tapes.append(pd.DataFrame(dict(panel=SYMBOL, date=date, bar_start=bars.index,
                                       forecast=encoded.reservoir.to_numpy())))
        for delay, parts in traces.items():
            trades, trace, _ = run_day(bars, encoded, delay, policy="original")
            expected, _ = replay(bars, encoded.reservoir, delay=delay, cost=COST)
            keys = ["signal_time", "entry_time", "exit_time", "side", "reason"]
            pd.testing.assert_frame_equal(trades[keys], expected[keys], check_dtype=False)
            original_counts[delay][date] = len(trades)
            if not trace.empty:
                parts.append(trace.assign(date=date, model="original"))

    tape = pd.concat(tapes, ignore_index=True)
    tape["bar_start"] = tape.bar_start.dt.tz_convert("UTC")
    features = roughness(tape).drop(columns="panel")
    decisions = {}
    for delay, parts in traces.items():
        if not parts:
            decisions[delay] = pd.DataFrame(columns=["bar_start"])
            continue
        trace = pd.concat(parts, ignore_index=True)
        # The frozen selector reads the local cutoff from its CSV timestamp representation.
        trace["next_executable_time"] = trace.next_executable_time.map(pd.Timestamp.isoformat,
                                                                       na_action="ignore")
        first, _ = first_decisions(trace)
        for column in ["bar_start", "next_executable_time", "original_exit_time"]:
            first[column] = pd.to_datetime(first[column], utc=True)
        merged = first.merge(features, on="bar_start", how="left", validate="one_to_one")
        np.testing.assert_allclose(merged.forecast, merged.tape_forecast)
        decisions[delay] = merged
    return decisions, original_counts


def forecast_duration(decisions, delay):
    """Use the frozen duration recurrence with strictly matured timestamps."""
    model = Duration()
    pending, forecasts = [], []
    for i, row in enumerate(decisions.sort_values("bar_start").itertuples()):
        issued = row.bar_start + MINUTE
        while pending and pending[0][0] < issued:
            _, _, diffusion, actual = heappop(pending)
            model.observe(diffusion, actual)

        alternate = issued + delay * MINUTE
        cutoff = pd.Timestamp(f"{row.date} 15:55", tz=NY)
        clock = (cutoff - alternate) / MINUTE
        measure = scales(row.entry_scale, row.forecast,
                         None if pd.isna(row.roughness) else row.roughness, clock)
        diffusion = (measure["distance"] / row.entry_scale) ** 2
        predictions = model.predict(diffusion, clock)

        actual = np.nan
        if pd.notna(row.next_executable_time) and alternate < cutoff:
            if row.next_executable_time != alternate or pd.isna(row.original_exit_time):
                raise ValueError("frozen alternate or original exit is unavailable")
            actual = (row.original_exit_time - alternate) / MINUTE
            if actual < 0 or actual != int(actual):
                raise ValueError("realized parent duration is outside the executable minute grid")
            heappush(pending, (row.original_exit_time, i, diffusion, actual))
        forecasts.append(dict(date=row.date, trade_id=row.trade_id, actual=actual,
                              mature_count=int(model.count), **predictions))
    return pd.DataFrame(forecasts, columns=["date", "trade_id", "actual", "mature_count", *PREDICTIONS])


def summarize(rows, original_counts):
    for column in ["actual", *PREDICTIONS]:
        rows[column] = rows[column].astype(float)
    outcomes = rows.dropna(subset=["actual"])
    scored = outcomes.loc[outcomes.mature_count.ge(WARMUP)]
    scored_dates = sorted(scored.date.unique())
    bootstrap_dates = [date for date in DATES if scored_dates and date >= scored_dates[0]]
    paired = None
    errors = scored[PREDICTIONS].apply(lambda y: (np.log1p(y) - np.log1p(scored.actual)) ** 2)
    by_day = scored.groupby("date").size().reindex(bootstrap_dates, fill_value=0)
    if not scored.empty:
        difference = errors.conditioned - errors.unconditional
        daily = difference.groupby(scored.date).sum().reindex(bootstrap_dates, fill_value=0)
        blocks = bootstrap_indexes(len(bootstrap_dates))
        totals = by_day.to_numpy()[blocks].sum(axis=1)
        valid = totals > 0
        sampled = daily.to_numpy()[blocks].sum(axis=1)[valid] / totals[valid]
        paired = dict(difference=float(difference.mean()),
                      ci95=np.quantile(sampled, [0.025, 0.975]).tolist())

    daily = pd.DataFrame(dict(original_positions=pd.Series(original_counts),
                             first_decisions=rows.groupby("date").size(),
                             executable_outcomes=outcomes.groupby("date").size(),
                             scored_positions=by_day)).reindex(DATES).fillna(0).astype(int)
    return dict(**daily.sum().to_dict(), warmup_outcomes=len(outcomes) - len(scored),
                scored_dates=scored_dates, post_warmup_dates=bootstrap_dates,
                scored_session_count=len(scored_dates), post_warmup_session_count=len(bootstrap_dates),
                median_actual_minutes=None if scored.empty else float(scored.actual.median()),
                forecasts={name: dict(log_mse=None if scored.empty else float(errors[name].mean()),
                                      median_prediction_minutes=None if scored.empty else float(scored[name].median()))
                           for name in PREDICTIONS},
                paired_conditioned_minus_unconditional=paired,
                daily=daily.rename_axis("date").reset_index().to_dict("records"))


def run(cache):
    frame, receipt = load_bars(cache)
    sessions, daily = session_coverage(frame)
    observed = sum(row["qualified_minutes"] for row in daily)
    complete = sum(not row["missing_minutes"] for row in daily)
    result = dict(source=receipt, duration_reference="e0d2b6a", session_timezone=NY,
                  coverage=dict(expected_sessions=len(DATES), complete_sessions=complete,
                                expected_minutes=390 * len(DATES), qualified_minutes=observed,
                                daily=daily),
                  warmup_matured_outcomes=WARMUP,
                  bootstrap=dict(draws=BOOTSTRAP_DRAWS, block_length_sessions=BLOCK_LENGTH,
                                 seed=SEED, resampling="circular", weighting="positions"),
                  primary_minimum_scored_positions=100, primary_minimum_scored_sessions=20,
                  primary=None, secondary=None, primary_result="incomplete_coverage")
    if complete != len(DATES):
        return result

    decisions, counts = build_decisions(sessions)
    for delay, key in enumerate(["primary", "secondary"]):
        rows = forecast_duration(decisions[delay], delay)
        result[key] = dict(extra_delay_minutes=delay, **summarize(rows, counts[delay]))

    primary = result["primary"]
    if primary["scored_positions"] < 100 or primary["scored_session_count"] < 20:
        result["primary_result"] = "insufficient_participation"
    else:
        upper = primary["paired_conditioned_minus_unconditional"]["ci95"][1]
        result["primary_result"] = "passed" if upper < 0 else "interval_criterion_failed"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="directory for the verified public Q4 2024 CSV")
    parser.add_argument("output", type=Path, help="destination JSON file")
    args = parser.parse_args()
    args.output.write_text(json.dumps(run(args.cache), indent=2, allow_nan=False) + "\n")
