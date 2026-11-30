"""Admission and minute reconstruction for the frozen MNQZ6 trade sample.

Only the named 2026-11-09 sample is admitted here.  The output preserves the
provider's row order, including ties in the feed-receive timestamp.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


SOURCE_URL = (
    "https://historicalfuturesdata.com/samples/MNQ/tick/"
    "cme.mnq.tick.MNQZ6.2026-11-09.parquet"
)
EXPECTED_NAME = "cme.mnq.tick.MNQZ6.2026-11-09.parquet"
EXPECTED_SHA256 = "0d2c7066dcd0b174b1ca93f866e820c1ea8df6b9b3f37f399e0f5b58197986c9"
EXPECTED_SIZE = 16_664_592
EXPECTED_ROWS = 3_254_762
EXPECTED_CONTRACT = "MNQZ6"
TICK_SIZE = 0.25
SAMPLE_START_UTC = pd.Timestamp("2026-11-09T00:00:00Z")
SAMPLE_END_UTC = pd.Timestamp("2026-11-10T00:00:00Z")
RTH_START_UTC = pd.Timestamp("2026-11-09T14:30:00Z")
RTH_END_UTC = pd.Timestamp("2026-11-09T21:00:00Z")  # end exclusive


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_and_admit(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    if path.name != EXPECTED_NAME:
        raise ValueError(f"only {EXPECTED_NAME} is admitted")
    if not path.is_file():
        raise FileNotFoundError(path)

    digest = _sha256(path)
    if digest != EXPECTED_SHA256:
        raise ValueError("tick source differs from the first received file")

    import pyarrow.parquet as pq

    parquet = pq.ParquetFile(path)
    schema = parquet.schema_arrow
    required = {"ts", "price", "volume", "symbol"}
    if not required.issubset(set(schema.names)):
        raise ValueError(f"tick schema missing required fields: {sorted(required - set(schema.names))}")
    if str(schema.field("ts").type) != "timestamp[ns, tz=UTC]":
        raise ValueError(f"unexpected timestamp field type: {schema.field('ts').type}")
    if str(schema.field("price").type) != "double":
        raise ValueError(f"unexpected price field type: {schema.field('price').type}")
    if str(schema.field("volume").type) != "uint32":
        raise ValueError(f"unexpected volume field type: {schema.field('volume').type}")
    rows = int(parquet.metadata.num_rows)
    size = path.stat().st_size
    if size != EXPECTED_SIZE or rows != EXPECTED_ROWS:
        raise ValueError(f"sample size/row count mismatch: bytes={size}, rows={rows}")

    # Read only the columns needed for the task; retain file order verbatim.
    frame = pd.read_parquet(path, columns=["ts", "price", "volume", "symbol"])
    if frame.isna().any().any():
        raise ValueError("null values in required tick columns")
    stamps = pd.DatetimeIndex(frame["ts"])
    if stamps.tz is None or str(stamps.tz) != "UTC":
        raise ValueError("provider timestamps are not timezone-aware UTC")
    if len(stamps) == 0 or stamps.min() < SAMPLE_START_UTC or stamps.max() >= SAMPLE_END_UTC:
        raise ValueError("sample contains timestamps outside the admitted UTC date")
    if not stamps.is_monotonic_increasing:
        raise ValueError("provider timestamp order decreases")
    if set(frame["symbol"].astype(str).unique()) != {EXPECTED_CONTRACT}:
        raise ValueError("sample contains an unexpected or mixed contract symbol")
    prices = frame["price"].to_numpy(dtype=np.float64)
    volumes = frame["volume"].to_numpy(dtype=np.float64)
    if not np.isfinite(prices).all() or not np.isfinite(volumes).all():
        raise ValueError("non-finite price or size")
    if (volumes <= 0).any() or not np.equal(volumes, np.floor(volumes)).all():
        raise ValueError("trade sizes must be positive integral contract counts")
    tick_units = prices / TICK_SIZE
    if not np.isclose(tick_units, np.rint(tick_units), rtol=0, atol=1e-8).all():
        raise ValueError("price is off the 0.25-point MNQ tick grid")

    frame = frame.rename(columns={"ts": "stamp_utc", "volume": "size"})
    # Avoid silently sorting: the stable row order is needed to resolve equal-ts
    # open/close observations during minute reconstruction.
    frame = frame.reset_index(drop=True)
    tied_adjacent = int(stamps.duplicated(keep="first").sum())
    session = (stamps >= RTH_START_UTC) & (stamps < RTH_END_UTC)
    rth_stamps = stamps[session]
    minute_bins = rth_stamps.floor("min").unique()
    receipt: dict[str, Any] = {
        "source_url": SOURCE_URL,
        "local_file": str(path),
        "sha256": digest,
        "bytes": size,
        "advertised_bytes_match": True,
        "integrity_method": "HTTP content-length/advertised size plus valid Parquet footer and locally computed SHA-256; no publisher SHA was advertised for this individual file",
        "rows": rows,
        "schema": {name: str(schema.field(name).type) for name in schema.names},
        "timestamp_semantics": "UTC nanosecond feed-receive timestamp; precision is not latency accuracy",
        "contract": EXPECTED_CONTRACT,
        "provider_order_preserved": True,
        "timestamp_non_decreasing": True,
        "duplicate_timestamp_rows": tied_adjacent,
        "tick_size": TICK_SIZE,
        "positive_integral_trade_sizes": True,
        "sample_utc_window": ["2026-11-09T00:00:00Z", "2026-11-10T00:00:00Z"],
        "rth_definition": "2026-11-09 09:30-16:00 America/New_York; half-open",
        "rth_trade_rows": int(session.sum()),
        "rth_distinct_minute_bins": int(len(minute_bins)),
        "rth_complete_390_minute_grid": bool(len(minute_bins) == 390),
        "limits": [
            "trade prints only; no BBO updates or resting depth",
            "feed-receive time is not exchange-event or order-arrival time",
            "trade sequence does not establish queue position or guaranteed fills",
            "sample license permits private/internal research and backtesting; no redistribution or commercial use",
        ],
    }
    # API columns use explicit names and UTC timestamps; values remain local to
    # the caller and are never printed or written by this module.
    return frame[["stamp_utc", "price", "size"]], receipt


def load(path: str | Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load and validate the one admitted MNQZ6 sample.

    Returns a DataFrame with timezone-aware UTC ``stamp_utc``, ``price``, and
    positive integer ``size`` columns, followed by a metadata receipt.
    """
    trades, receipt = _read_and_admit(Path(path).resolve())
    # The independent archived OHLCV is the pre-exposed discovery replay.
    # Restrict its use to the one admitted date and store only aggregate
    # concordance counts, not individual prices or row-level comparisons.
    from experiments.auction_memory.panels import load as load_panel

    receipt["archived_ohlcv_concordance"] = compare_rth_to_discovery(
        trades, load_panel("discovery")
    )
    return trades, receipt


def reconstruct_rth_minutes(trades: pd.DataFrame) -> pd.DataFrame:
    """Aggregate admitted trade rows to UTC minute-start OHLCV for RTH."""
    needed = {"stamp_utc", "price", "size"}
    if not needed.issubset(trades.columns):
        raise ValueError(f"trades must contain {sorted(needed)}")
    stamps = pd.DatetimeIndex(trades["stamp_utc"])
    if stamps.tz is None or str(stamps.tz) != "UTC" or not stamps.is_monotonic_increasing:
        raise ValueError("trades must retain monotonic UTC provider timestamps")
    mask = (stamps >= RTH_START_UTC) & (stamps < RTH_END_UTC)
    selected = trades.loc[mask, ["stamp_utc", "price", "size"]].copy()
    selected["minute_utc"] = pd.DatetimeIndex(selected["stamp_utc"]).floor("min")
    grouped = selected.groupby("minute_utc", sort=True, observed=True)
    result = grouped.agg(
        open=("price", "first"), high=("price", "max"), low=("price", "min"),
        close=("price", "last"), volume=("size", "sum"),
    )
    result.index = pd.DatetimeIndex(result.index, name="timestamp_utc")
    return result


def compare_rth_to_discovery(
    trades: pd.DataFrame,
    discovery_bars: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare tick OHLCV with the admitted Nov 9 archive at minute shifts.

    ``shift_minutes`` means the archived minute labels are translated by that
    many minutes before matching tick-derived UTC minute-start labels.
    Only counts and error summaries are returned, never row-level prices.
    """
    candidates = [row for row in discovery_bars if row.get("date") == "2026-11-09"]
    if len(candidates) != 390:
        raise ValueError(f"expected exactly 390 archived Nov 9 bars, got {len(candidates)}")
    archived = pd.DataFrame(candidates)
    archived["timestamp"] = pd.to_datetime(archived["date"]) + pd.to_timedelta(archived["minute"], unit="min")
    archived["timestamp"] = archived["timestamp"].dt.tz_localize("America/New_York").dt.tz_convert("UTC")
    archived = archived.set_index("timestamp").sort_index()[["open", "high", "low", "close", "volume"]]
    reconstructed = reconstruct_rth_minutes(trades)
    fields = ["open", "high", "low", "close", "volume"]
    report: dict[str, Any] = {"archive_date": "2026-11-09", "tick_minute_bins": int(len(reconstructed)), "archive_minute_bars": int(len(archived)), "shifts": {}}
    for shift in (-1, 0, 1):
        aligned = archived.copy()
        aligned.index = aligned.index + pd.Timedelta(minutes=shift)
        common = reconstructed.index.intersection(aligned.index)
        left = reconstructed.loc[common, fields].to_numpy(dtype=np.float64)
        right = aligned.loc[common, fields].to_numpy(dtype=np.float64)
        diff = np.abs(left - right)
        equal = np.isclose(left, right, rtol=0, atol=1e-9)
        report["shifts"][str(shift)] = {
            "matched_minute_count": int(len(common)),
            "exact_field_matches": int(equal.sum()),
            "field_comparisons": int(equal.size),
            "all_fields_match": bool(equal.all() and len(common) == 390),
            "max_absolute_error_by_field": {field: float(diff[:, i].max()) if len(diff) else None for i, field in enumerate(fields)},
        }
    return report
