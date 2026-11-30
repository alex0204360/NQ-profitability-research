"""Build complete-session OHLCV panels from frozen discovery and external data.

This module deliberately delegates source verification, timezone handling, and
external-source QA to the already pinned ``hold_work.sources`` implementation.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from experiments.hold_work.sources import _load_discovery, _load_external


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Convert a New York indexed OHLCV frame into the public panel schema."""
    result: list[dict[str, Any]] = []
    for timestamp, row in frame.iterrows():
        stamp = pd.Timestamp(timestamp)
        result.append({
            "date": stamp.date().isoformat(),
            "minute": stamp.hour * 60 + stamp.minute,
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row["volume"]),
        })
    return result


def omitted_discovery_sessions(repo_root: str | Path | None = None) -> list[dict[str, Any]]:
    """List discovery dates omitted because they do not have 390 RTH bars."""
    from experiments.hold_work.sources import ROOT

    root = Path(repo_root).resolve() if repo_root is not None else ROOT
    frame, _ = _load_discovery(root)
    counts = frame.groupby("date", sort=True).size()
    return [
        {"date": str(date), "count": int(count)}
        for date, count in counts.items()
        if int(count) != 390
    ]


def load(panel: str, market_dir: str | Path = "/workspace/work/market") -> list[dict[str, Any]]:
    """Return sorted complete 390-minute RTH sessions for ``discovery`` or ``external``.

    Each row contains ``date`` (ISO date), ``minute`` (minutes since midnight
    Eastern Time), and float ``open``, ``high``, ``low``, ``close``, ``volume``.
    External CSVs are hash-checked and jointly QA-validated by the existing
    pinned source loader before any rows are returned.
    """
    if panel not in {"discovery", "external"}:
        raise ValueError("panel must be 'discovery' or 'external'")

    if panel == "discovery":
        from experiments.hold_work.sources import ROOT

        frame, _ = _load_discovery(ROOT)
    else:
        from experiments.hold_work.sources import ROOT

        frames, _ = _load_external(ROOT, Path(market_dir).resolve())
        frame = frames["MNQ.csv"]

    complete_dates = frame.groupby(frame.index.date, sort=True).size()
    keep = {date for date, count in complete_dates.items() if int(count) == 390}
    frame = frame.loc[[stamp.date() in keep for stamp in frame.index]].sort_index()
    rows = _records(frame)

    # Guard the output contract and session completeness after conversion.
    dates: dict[str, int] = {}
    for row in rows:
        dates[row["date"]] = dates.get(row["date"], 0) + 1
    if any(count != 390 for count in dates.values()):
        raise ValueError("panel contains a session that is not exactly 390 minutes")
    return rows
