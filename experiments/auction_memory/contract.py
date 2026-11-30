"""Read byte-pinned, single-contract MNQ minute bars for optional panels."""
from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


FIELDS = ("open", "high", "low", "close", "volume")
REQUIRED = ("timestamp", "symbol", "instrument_id", "rtype", "publisher_id", *FIELDS)
ET = "America/New_York"


def _as_date(value: str | date) -> date:
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"expected an ISO calendar date, got {value!r}") from exc


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _validated_contract(path: Path, symbol: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    actual_sha = _sha256(path)
    frame = pd.read_csv(path, dtype={"timestamp": str, "symbol": str})
    missing = [column for column in REQUIRED if column not in frame.columns]
    if missing:
        raise ValueError(f"missing required CSV columns: {missing}")
    frame = frame.loc[frame.symbol.eq(symbol)].copy()
    if frame.empty:
        raise ValueError(f"no rows for requested contract symbol {symbol!r}")

    # The pinned vendor CSV records UTC explicitly in every timestamp.
    timestamp_text = frame.timestamp.astype(str)
    if not timestamp_text.str.endswith("+00:00").all():
        raise ValueError("contract timestamps must carry an explicit +00:00 UTC offset")
    stamps = pd.to_datetime(timestamp_text, utc=True, errors="coerce")
    if stamps.isna().any():
        raise ValueError("invalid contract timestamp")
    index = pd.DatetimeIndex(stamps)
    if not index.is_monotonic_increasing or not index.is_unique:
        raise ValueError("contract timestamps must be ordered and unique")
    if ((index.second != 0) | (index.microsecond != 0) | (index.nanosecond != 0)).any():
        raise ValueError("contract timestamps must be UTC minute starts")

    for column in ("instrument_id", "rtype", "publisher_id", *FIELDS):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if not np.isfinite(frame[["instrument_id", "rtype", "publisher_id", *FIELDS]].to_numpy(dtype=float)).all():
        raise ValueError("non-finite or invalid numeric field in contract rows")
    if frame.instrument_id.nunique() != 1:
        raise ValueError("requested contract does not have one stable instrument_id")
    if (frame.instrument_id <= 0).any() or not frame.instrument_id.eq(np.floor(frame.instrument_id)).all():
        raise ValueError("instrument_id must be a positive integer")
    if not frame.rtype.eq(33).all():
        raise ValueError("requested contract rows must all have rtype 33")
    if not frame.publisher_id.eq(1).all():
        raise ValueError("requested contract rows must all have publisher_id 1")
    if (frame.volume < 0).any() or not frame.volume.eq(np.floor(frame.volume)).all():
        raise ValueError("volume must be an integral nonnegative trade count")
    if (frame.high < frame[["open", "close"]].max(axis=1)).any() or (
        frame.low > frame[["open", "close"]].min(axis=1)
    ).any() or (frame.high < frame.low).any():
        raise ValueError("invalid OHLC bounds in contract rows")
    prices = frame[["open", "high", "low", "close"]].to_numpy(dtype=float)
    if not np.isclose(prices * 4, np.round(prices * 4), rtol=0, atol=1e-8).all():
        raise ValueError("MNQ OHLC prices must lie on the 0.25-point tick grid")

    frame.index = index
    frame.index.name = "timestamp"
    receipt = {
        "path": str(path),
        "sha256": actual_sha,
        "symbol": symbol,
        "instrument_id": int(frame.instrument_id.iloc[0]),
        "rtype": 33,
        "publisher_id": 1,
        "contract_source_rows": int(len(frame)),
        "timestamp_timezone": "UTC",
        "timestamp_convention": "minute_start",
        "session_timezone": ET,
        "tick_size": 0.25,
    }
    return frame, receipt


def load_contract(
    path: str | Path,
    start: str | date,
    end: str | date,
    symbol: str,
    sha256: str,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
    """Load a SHA-pinned single MNQ contract and admit only full ET RTH sessions.

    ``start`` and ``end`` are inclusive ET calendar dates. Coverage contains
    every Monday-Friday date in that interval, including zero-row holidays and
    short sessions. Only dates with precisely the 390 minute starts from 09:30
    through 15:59 ET are returned in ``bars``.
    """
    file_path = Path(path).resolve()
    expected_sha = str(sha256).lower()
    if len(expected_sha) != 64 or any(ch not in "0123456789abcdef" for ch in expected_sha):
        raise ValueError("sha256 must be a 64-character hexadecimal digest")
    actual_sha = _sha256(file_path)
    if actual_sha != expected_sha:
        raise ValueError(f"contract source SHA256 mismatch: {actual_sha}")
    start_date, end_date = _as_date(start), _as_date(end)
    if end_date < start_date:
        raise ValueError("end date precedes start date")
    if not symbol:
        raise ValueError("symbol must be a non-empty contract identifier")

    frame, receipt = _validated_contract(file_path, symbol)
    et_index = frame.index.tz_convert(ET)
    frame = frame.loc[(et_index.date >= start_date) & (et_index.date <= end_date)].copy()
    et_index = frame.index.tz_convert(ET)
    frame.index = et_index

    coverage: dict[str, dict[str, Any]] = {}
    admitted: set[str] = set()
    scheduled = pd.date_range(start_date, end_date, freq="B")
    for day in scheduled:
        day_text = day.date().isoformat()
        session = frame.loc[
            (frame.index.date == day.date())
            & (frame.index.time >= pd.Timestamp("09:30").time())
            & (frame.index.time <= pd.Timestamp("15:59").time())
        ]
        count = int(len(session))
        expected = pd.date_range(f"{day_text} 09:30", periods=390, freq="min", tz=ET)
        exact_grid = session.index.equals(expected)
        is_admitted = count == 390 and exact_grid
        quality = "complete_390_exact_et_grid" if is_admitted else (
            f"incomplete_session_{count}_of_390" if count != 390 else "session_grid_mismatch"
        )
        coverage[day_text] = {
            "count": count,
            "quality": quality,
            "admission": bool(is_admitted),
        }
        if is_admitted:
            admitted.add(day_text)

    bars: list[dict[str, Any]] = []
    selected = frame.loc[
        [
            stamp.date().isoformat() in admitted
            and pd.Timestamp("09:30").time() <= stamp.time() <= pd.Timestamp("15:59").time()
            for stamp in frame.index
        ]
    ]
    for stamp, row in selected.iterrows():
        bars.append({
            "date": stamp.date().isoformat(),
            "minute": stamp.hour * 60 + stamp.minute,
            "open": float(row.open),
            "high": float(row.high),
            "low": float(row.low),
            "close": float(row.close),
            "volume": float(row.volume),
        })
    receipt.update({
        "requested_start": start_date.isoformat(),
        "requested_end": end_date.isoformat(),
        "returned_sessions": len(admitted),
        "returned_bars": len(bars),
    })
    return bars, coverage, receipt
