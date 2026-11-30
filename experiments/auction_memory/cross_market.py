"""Validate and align pinned 2026 MNQ, ES, YM, and RTY minute panels."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


SOURCE_REPO = "axb0306/cme-futures-ohlc"
SOURCE_COMMIT = "60abd3fb6369c6ce0b6a4a65b0f2562fc96b1264"
RAW_BASE = f"https://raw.githubusercontent.com/{SOURCE_REPO}/{SOURCE_COMMIT}"
ET = "America/New_York"
OHLC = ("open", "high", "low", "close")
OHLCV = (*OHLC, "volume")
RTH_START = "09:30"
RTH_LAST = "15:59"
MINUTE_PRICE_TOLERANCE = 1e-7
FIVE_MINUTE_PRICE_TOLERANCE = 1e-8

# Git blob IDs pin exact file bytes at SOURCE_COMMIT.
FILES = {
    "MNQ": {
        "tick": 0.25,
        "minute": ("MNQ/MNQ_1min_20260120_20260415.csv", "946c6b76d68548e5b1fe584b6e16de0f19f6d0d4"),
        "five": ("MNQ/MNQ_5min_20260120_20260415.csv", "079f0e098b63fcecee9231831185debf11f90b0e"),
    },
    "ES": {
        "tick": 0.25,
        "minute": ("ES/ES_1min_20260120_20260415.csv", "1c40a7db43166ccb50d7d2d297d606d7a8d0ee38"),
        "five": ("ES/ES_5min_20260120_20260415.csv", "13ec2566013a06ab6372d41d88faf9563a3be7f8"),
    },
    "YM": {
        "tick": 1.0,
        "minute": ("YM/YM_1min_20260120_20260415.csv", "5f92ef6ca56ec55e3d55bc6f5021a7dcef4eec1e"),
        "five": ("YM/YM_5min_20260120_20260415.csv", "7b10714fc13ff265e412dd3f45e226b9fbafe334"),
    },
    "RTY": {
        "tick": 0.1,
        "minute": ("RTY/RTY_1min_20260120_20260415.csv", "b8e297a861935e8f5312bde66623271bbb2b63fd"),
        "five": ("RTY/RTY_5min_20260120_20260415.csv", "8295029d001cff02e5c286a02c5a6f512852246a"),
    },
}


def _git_blob_sha1(data: bytes) -> str:
    header = b"blob " + str(len(data)).encode("ascii") + b"\0"
    return hashlib.sha1(header + data).hexdigest()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_frame(path: Path, symbol: str, timeframe: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw = path.read_bytes()
    relpath, expected_blob = FILES[symbol][timeframe]
    actual_blob = _git_blob_sha1(raw)
    if actual_blob != expected_blob:
        raise ValueError(f"pinned Git blob mismatch for {path.name}: {actual_blob}")

    frame = pd.read_csv(path)
    required = {"datetime", *OHLCV}
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise ValueError(f"{path.name} is missing columns {missing}")
    text = frame.pop("datetime").astype(str)
    stamps = pd.to_datetime(text, utc=True, errors="coerce")
    if stamps.isna().any():
        raise ValueError(f"invalid timestamp in {path.name}")
    index = pd.DatetimeIndex(stamps).tz_convert(ET)
    if not index.is_monotonic_increasing or not index.is_unique:
        raise ValueError(f"timestamps in {path.name} must be unique and monotonic")
    if ((index.second != 0) | (index.microsecond != 0) | (index.nanosecond != 0)).any():
        raise ValueError(f"timestamps in {path.name} must be minute starts")

    for column in OHLCV:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    values = frame.loc[:, OHLCV].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError(f"non-finite OHLCV in {path.name}")
    if (frame.volume < 0).any() or not np.isclose(
        frame.volume.to_numpy(dtype=float),
        np.round(frame.volume.to_numpy(dtype=float)),
        rtol=0,
        atol=1e-9,
    ).all():
        raise ValueError(f"volume in {path.name} must be a nonnegative integer")
    if (
        (frame.high < frame[["open", "close"]].max(axis=1)).any()
        or (frame.low > frame[["open", "close"]].min(axis=1)).any()
        or (frame.high < frame.low).any()
    ):
        raise ValueError(f"invalid OHLC bounds in {path.name}")
    tick = float(FILES[symbol]["tick"])
    if not np.isclose(
        frame.loc[:, OHLC].to_numpy(dtype=float) / tick,
        np.round(frame.loc[:, OHLC].to_numpy(dtype=float) / tick),
        rtol=0,
        atol=MINUTE_PRICE_TOLERANCE / tick,
    ).all():
        raise ValueError(f"{symbol} prices in {path.name} do not lie on the {tick:g} tick grid")

    frame.index = index
    frame.index.name = "timestamp"
    meta = {
        "path": str(path),
        "url": f"{RAW_BASE}/{relpath}",
        "git_blob_sha1": actual_blob,
        "sha256": _sha256(raw),
        "bytes": len(raw),
        "rows": len(frame),
    }
    return frame.loc[:, OHLCV], meta


def _rth(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.between_time(RTH_START, RTH_LAST, inclusive="both")


def _expected_minutes(day: str) -> pd.DatetimeIndex:
    return pd.date_range(f"{day} {RTH_START}", periods=390, freq="min", tz=ET)


def _expected_five_minutes(day: str) -> pd.DatetimeIndex:
    return pd.date_range(f"{day} {RTH_START}", periods=78, freq="5min", tz=ET)


def _five_minute_audit(
    minute: pd.DataFrame,
    five: pd.DataFrame,
    symbol: str,
    baseline_dates: list[str],
) -> dict[str, Any]:
    tick = float(FILES[symbol]["tick"])
    minute_days = {
        str(day): group
        for day, group in _rth(minute).groupby(_rth(minute).index.strftime("%Y-%m-%d"), sort=True)
    }
    five_rth = _rth(five)
    five_days = {
        str(day): group
        for day, group in five_rth.groupby(five_rth.index.strftime("%Y-%m-%d"), sort=True)
    }
    stats: dict[str, Any] = {
        "baseline_sessions": len(baseline_dates),
        "expected_groups": 78 * len(baseline_dates),
        "minute_complete_sessions": 0,
        "valid_published_sessions": 0,
        "aligned_groups": 0,
        "exact_ohlcv_groups": 0,
        "within_price_tolerance_and_exact_volume_groups": 0,
        "minute_group_rows": 0,
        "published_group_rows": 0,
        "column_exact_counts": {column: 0 for column in OHLCV},
        "column_tolerance_counts": {column: 0 for column in OHLC},
        "price_tolerance": FIVE_MINUTE_PRICE_TOLERANCE,
        "volume_tolerance": 0,
        "max_abs_price_error": 0.0,
        "missing_or_invalid_dates": [],
    }
    for day in baseline_dates:
        minute_day = minute_days.get(day, minute.iloc[0:0])
        expected_1m = _expected_minutes(day)
        if not minute_day.index.equals(expected_1m):
            stats["missing_or_invalid_dates"].append({"date": day, "reason": "minute_session_not_exact_390"})
            continue
        stats["minute_complete_sessions"] += 1
        aggregate = minute_day.resample("5min", label="left", closed="left", origin="start_day").agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
        ).dropna()
        expected_5m = _expected_five_minutes(day)
        if not aggregate.index.equals(expected_5m):
            stats["missing_or_invalid_dates"].append({"date": day, "reason": "minute_rollup_not_exact_78"})
            continue
        stats["minute_group_rows"] += len(aggregate)

        published_day = five_days.get(day, five.iloc[0:0])
        published_day = published_day.loc[published_day.index.minute % 5 == 0]
        if not published_day.index.equals(expected_5m):
            stats["missing_or_invalid_dates"].append({
                "date": day,
                "reason": "published_5min_session_not_exact_78",
                "count": int(len(published_day)),
            })
            continue
        stats["valid_published_sessions"] += 1
        stats["published_group_rows"] += len(published_day)
        stats["aligned_groups"] += len(expected_5m)

        left = aggregate.loc[:, OHLCV].to_numpy(dtype=float)
        right = published_day.loc[:, OHLCV].to_numpy(dtype=float)
        diffs = np.abs(left[:, :4] - right[:, :4])
        price_near = diffs <= FIVE_MINUTE_PRICE_TOLERANCE
        volume_equal = left[:, 4] == right[:, 4]
        row_exact = (left == right).all(axis=1)
        row_near = price_near.all(axis=1) & volume_equal
        stats["exact_ohlcv_groups"] += int(row_exact.sum())
        stats["within_price_tolerance_and_exact_volume_groups"] += int(row_near.sum())
        stats["max_abs_price_error"] = max(stats["max_abs_price_error"], float(diffs.max(initial=0.0)))
        for col_i, column in enumerate(OHLC):
            stats["column_exact_counts"][column] += int((left[:, col_i] == right[:, col_i]).sum())
            stats["column_tolerance_counts"][column] += int(price_near[:, col_i].sum())
        stats["column_exact_counts"]["volume"] += int(volume_equal.sum())

    # A complete 5-minute OHLC row must itself obey the same exchange tick grid.
    if stats["aligned_groups"]:
        for column in OHLC:
            deltas = five.loc[:, column].to_numpy(dtype=float) / tick
            if not np.isclose(deltas, np.round(deltas), rtol=0, atol=MINUTE_PRICE_TOLERANCE / tick).all():
                raise ValueError(f"invalid {symbol} price tick in published five-minute source")
    return stats


def load(market_dir: str | Path = "/workspace/work/market") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Verify, audit, and align full RTH sessions for MNQ/ES/YM/RTY.

    The pinned source's naive timestamps are interpreted as UTC, then converted
    to America/New_York. The result admits only the 60 previously complete MNQ
    RTH dates on which every symbol has the exact same 390 minute starts.
    """
    root = Path(market_dir).resolve()
    minute_frames: dict[str, pd.DataFrame] = {}
    five_frames: dict[str, pd.DataFrame] = {}
    files_receipt: dict[str, dict[str, dict[str, Any]]] = {}
    for symbol, spec in FILES.items():
        minute_path = root / Path(spec["minute"][0]).name
        five_path = root / Path(spec["five"][0]).name
        minute_frames[symbol], minute_meta = _read_frame(minute_path, symbol, "minute")
        five_frames[symbol], five_meta = _read_frame(five_path, symbol, "five")
        files_receipt[symbol] = {"1min": minute_meta, "5min": five_meta, "native_tick": spec["tick"]}

    rth_frames = {symbol: _rth(frame) for symbol, frame in minute_frames.items()}
    minute_days = {
        symbol: {
            str(day): group
            for day, group in frame.groupby(frame.index.strftime("%Y-%m-%d"), sort=True)
        }
        for symbol, frame in rth_frames.items()
    }
    mnq_days = minute_days["MNQ"]
    baseline_dates = [
        day for day, group in mnq_days.items()
        if len(group) == 390 and group.index.equals(_expected_minutes(day))
    ]
    if len(baseline_dates) != 60:
        raise ValueError(f"expected 60 previously admitted MNQ dates, found {len(baseline_dates)}")

    session_records: list[dict[str, Any]] = []
    exclusions: dict[str, Any] = {}
    symbol_coverage: dict[str, dict[str, Any]] = {}
    for symbol in FILES:
        symbol_coverage[symbol] = {
            "baseline_sessions": len(baseline_dates),
            "complete_sessions": 0,
            "incomplete_dates": [],
            "bars": 0,
        }
        for day in baseline_dates:
            group = minute_days[symbol].get(day, minute_frames[symbol].iloc[0:0])
            symbol_coverage[symbol]["bars"] += int(len(group))
            if group.index.equals(_expected_minutes(day)):
                symbol_coverage[symbol]["complete_sessions"] += 1
            else:
                symbol_coverage[symbol]["incomplete_dates"].append(day)

    for day in baseline_dates:
        expected = _expected_minutes(day)
        date_frames: dict[str, pd.DataFrame] = {}
        problems: dict[str, Any] = {}
        for symbol in FILES:
            group = minute_days[symbol].get(day, minute_frames[symbol].iloc[0:0])
            if not group.index.equals(expected):
                missing = expected.difference(group.index)
                unexpected = group.index.difference(expected)
                problems[symbol] = {
                    "count": int(len(group)),
                    "expected_count": 390,
                    "missing_minutes": [
                        int((stamp - expected[0]).total_seconds() // 60) for stamp in missing
                    ],
                    "unexpected_minutes": [
                        int((stamp - expected[0]).total_seconds() // 60) for stamp in unexpected
                    ],
                    "reason": "session_grid_mismatch",
                }
            else:
                date_frames[symbol] = group
        # Require every symbol to share the exact MNQ minute grid.
        if problems or len(date_frames) != len(FILES):
            exclusions[day] = problems or {"reason": "symbol_session_incomplete"}
            continue
        first_index = date_frames["MNQ"].index
        if any(not date_frames[symbol].index.equals(first_index) for symbol in FILES):
            exclusions[day] = {symbol: {"reason": "timestamps_do_not_match_mnq"} for symbol in FILES}
            continue
        record: dict[str, Any] = {"date": day}
        for symbol, group in date_frames.items():
            bars = []
            for stamp, row in group.iterrows():
                bars.append({
                    "date": day,
                    "minute": int(stamp.hour * 60 + stamp.minute),
                    "open": float(row.open),
                    "high": float(row.high),
                    "low": float(row.low),
                    "close": float(row.close),
                    "volume": float(row.volume),
                })
            record[symbol] = bars
        session_records.append(record)

    five_minute_audit = {
        symbol: _five_minute_audit(minute_frames[symbol], five_frames[symbol], symbol, baseline_dates)
        for symbol in FILES
    }
    receipt = {
        "source_repo": SOURCE_REPO,
        "source_commit": SOURCE_COMMIT,
        "timestamp_source_convention": "UTC minute start, converted to America/New_York",
        "session_rule": "09:30 through 15:59 ET, exactly 390 unique minute starts",
        "price_grid_tolerance": MINUTE_PRICE_TOLERANCE,
        "five_minute_price_tolerance": FIVE_MINUTE_PRICE_TOLERANCE,
        "volume_tolerance": 0,
        "symbols": files_receipt,
        "baseline_mnq_dates": baseline_dates,
        "baseline_mnq_date_count": len(baseline_dates),
        "included_date_count": len(session_records),
        "included_dates": [record["date"] for record in session_records],
        "excluded_dates": exclusions,
        "session_coverage": symbol_coverage,
        "five_minute_reconciliation": five_minute_audit,
    }
    return session_records, receipt
