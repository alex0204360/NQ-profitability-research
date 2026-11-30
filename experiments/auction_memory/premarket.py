"""Load only already-exposed MNQ dates and their 06:00–15:59 ET bars.

This adapter is for historical exploration of the three previously exposed
cohorts. It does not load or infer strategy outcomes. Quarterly Kaggle files are
streamed from an ephemeral temporary file and removed after each call.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import tempfile
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from zoneinfo import ZoneInfo


NY = ZoneInfo("America/New_York")
TICK = 0.25
RTH_START = 9 * 60 + 30
RTH_END = 15 * 60 + 59
PRE_START = 6 * 60
PRE_END = 9 * 60 + 29
MIN_PRE_MINUTES = 189

EXTERNAL_SHA256 = {
    "MNQ.csv": "129623f45308a98a1a345473ac5fe4d03d5d53f7dd177a608d946eb3d3d6ea99",
    "MNQ_5min.csv": "1e42bc9a8a682c19e7cd460ab003b522b8643bda23b70e5f8235633d1ccf08f4",
}
EXTERNAL_COMMIT = "60abd3fb6369c6ce0b6a4a65b0f2562fc96b1264"

QUARTERLY = {
    "z3": {
        "file": "mnq-1m/mnq-q4-2023.csv",
        "url": "https://www.kaggle.com/api/v1/datasets/download/brandenmorris/mnq-1m-q4-2022-q4-2025-ts-ohlcv-sym/mnq-1m%2Fmnq-q4-2023.csv?datasetVersionNumber=1",
        "sha256": "a5d7bc9c2dcbb055a62d4ba968d0486d43a44bfa050f796f6575c7945b239469",
        "bytes": 6_951_785,
        "etag": "543e97077b62c2303efd5bc29bf5b5ee",
        "symbol": "MNQZ3",
        "instrument_id": 34070,
        "start": date(2023, 10, 2),
        "end": date(2023, 11, 10),
        "expected_sessions": 30,
    },
    "z4": {
        "file": "mnq-1m/mnq-q4-2024.csv",
        "url": "https://www.kaggle.com/api/v1/datasets/download/brandenmorris/mnq-1m-q4-2022-q4-2025-ts-ohlcv-sym/mnq-1m%2Fmnq-q4-2024.csv?datasetVersionNumber=1",
        "sha256": "faad2f3fffb8e19ef93e1866a5c7c9c1102a78f059fc4ba8846e5a13ea8a4308",
        "bytes": 7_648_205,
        "etag": "87eecb03892d4c3954708864838e165c",
        "symbol": "MNQZ4",
        "instrument_id": 42008411,
        "start": date(2024, 10, 1),
        "end": date(2024, 11, 25),
        "expected_sessions": 40,
    },
}


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _business_dates(start: date, end: date) -> list[str]:
    """Weekday dates in the registered windows; neither window has a full RTH holiday."""
    result = []
    current = start
    while current <= end:
        if current.weekday() < 5:
            result.append(current.isoformat())
        current += timedelta(days=1)
    return result


def _timestamp(value: str, naive_utc: bool) -> datetime:
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        if not naive_utc:
            raise ValueError("unexpected naive timestamp")
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(NY)


def _validate_bar(bar: dict[str, Any], source: str, stamp: datetime) -> None:
    prices = [bar[k] for k in ("open", "high", "low", "close")]
    if not all(isinstance(v, (int, float)) for v in prices + [bar["volume"]]):
        raise ValueError(f"non-numeric selected bar in {source} at {stamp.isoformat()}")
    if any(not math.isfinite(float(v)) for v in prices + [bar["volume"]]):
        raise ValueError(f"non-finite selected bar in {source} at {stamp.isoformat()}")
    if any(abs(float(v) / TICK - round(float(v) / TICK)) > 1e-8 for v in prices):
        raise ValueError(f"off-tick selected OHLC in {source} at {stamp.isoformat()}")
    if bar["high"] < max(bar["open"], bar["close"], bar["low"]):
        raise ValueError(f"invalid high bound in {source} at {stamp.isoformat()}")
    if bar["low"] > min(bar["open"], bar["close"], bar["high"]):
        raise ValueError(f"invalid low bound in {source} at {stamp.isoformat()}")
    volume = float(bar["volume"])
    if volume < 0 or abs(volume - round(volume)) > 1e-8:
        raise ValueError(f"invalid trade volume in {source} at {stamp.isoformat()}")
    bar["volume"] = int(round(volume))


def _read_external(market_dir: Path) -> tuple[list[dict], dict]:
    receipt_path = market_dir / "qa" / "source.json"
    if not receipt_path.is_file():
        raise FileNotFoundError(f"missing pinned external QA receipt: {receipt_path}")
    source_receipt = json.loads(receipt_path.read_text())
    if source_receipt.get("source_commit") != EXTERNAL_COMMIT:
        raise ValueError("external archive receipt is not for the frozen source commit")
    if source_receipt.get("hashes") != EXTERNAL_SHA256:
        raise ValueError("external archive receipt hashes differ from frozen hashes")
    dates = source_receipt.get("included_dates")
    if not isinstance(dates, list) or len(dates) != 60 or len(set(dates)) != 60:
        raise ValueError("expected exactly 60 pinned exposed external RTH dates")
    if dates != sorted(dates) or dates[0] != "2026-01-20" or dates[-1] != "2026-04-15":
        raise ValueError("unexpected exposed external date boundaries")

    digests = {}
    for filename, expected in EXTERNAL_SHA256.items():
        path = market_dir / filename
        if not path.is_file():
            raise FileNotFoundError(path)
        actual, size = _hash_file(path)
        if actual != expected:
            raise ValueError(f"external source hash mismatch for {filename}: {actual}")
        digests[filename] = {"sha256": actual, "bytes": size}

    allowed = set(dates)
    by_date: dict[str, dict[int, dict]] = {}
    timestamp_order: list[datetime] = []
    with (market_dir / "MNQ.csv").open("r", newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != ["datetime", "open", "high", "low", "close", "volume"]:
            raise ValueError("unexpected external CSV schema")
        for row in reader:
            # The frozen source loader interprets these timezone-naive labels as UTC.
            stamp = _timestamp(row["datetime"], naive_utc=True)
            d = stamp.date().isoformat()
            minute = stamp.hour * 60 + stamp.minute
            if d not in allowed or not PRE_START <= minute <= RTH_END:
                continue
            bar = {key: float(row[key]) for key in ("open", "high", "low", "close", "volume")}
            _validate_bar(bar, "MNQ.csv", stamp)
            if minute in by_date.setdefault(d, {}):
                raise ValueError(f"duplicate selected minute {d} {minute}")
            by_date[d][minute] = bar
            timestamp_order.append(stamp)
    _check_order(timestamp_order, "external MNQ.csv")
    sessions, receipt = _make_sessions(dates, by_date, "external", {
        "source_commit": EXTERNAL_COMMIT,
        "digests": digests,
        "exposed_rth_dates": dates,
        "qa_excluded_dates": source_receipt.get("excluded_weekdays", {}),
        "qa_hashes": source_receipt["hashes"],
    })
    if receipt["rth_full_dates"] != 60:
        raise ValueError("external source no longer contains the 60 pinned full RTH sessions")
    return sessions, receipt


def _download_quarterly(spec: dict) -> tuple[Path, tempfile.TemporaryDirectory]:
    temp = tempfile.TemporaryDirectory(prefix="mnq-premarket-")
    path = Path(temp.name) / Path(spec["file"]).name
    request = urllib.request.Request(spec["url"], headers={"User-Agent": "Codex research adapter"})
    with urllib.request.urlopen(request, timeout=90) as response, path.open("wb") as target:
        etag = response.headers.get("ETag", "").strip('"')
        if etag and etag != spec["etag"]:
            temp.cleanup()
            raise ValueError(f"quarter file ETag mismatch: {etag}")
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            target.write(chunk)
    digest, size = _hash_file(path)
    if digest != spec["sha256"] or size != spec["bytes"]:
        temp.cleanup()
        raise ValueError(f"quarter file checksum/size mismatch: sha256={digest}, bytes={size}")
    return path, temp


def _read_quarter(name: str) -> tuple[list[dict], dict]:
    spec = QUARTERLY[name]
    expected_dates = _business_dates(spec["start"], spec["end"])
    if len(expected_dates) != spec["expected_sessions"]:
        raise AssertionError("frozen exposed session calendar does not match its expected count")
    path, temp = _download_quarterly(spec)
    try:
        by_date: dict[str, dict[int, dict]] = {}
        timestamp_order: list[datetime] = []
        instrument_ids: set[int] = set()
        with path.open("r", newline="", encoding="utf-8") as source:
            reader = csv.DictReader(source)
            expected_header = ["timestamp", "rtype", "publisher_id", "instrument_id", "open", "high", "low", "close", "volume", "symbol"]
            if reader.fieldnames != expected_header:
                raise ValueError(f"unexpected quarterly CSV schema: {reader.fieldnames}")
            for row in reader:
                stamp = _timestamp(row["timestamp"], naive_utc=False)
                d = stamp.date().isoformat()
                minute = stamp.hour * 60 + stamp.minute
                if d not in set(expected_dates) or not PRE_START <= minute <= RTH_END:
                    continue
                # Read prices/volume only after the frozen date and local clock gates.
                if row["symbol"] != spec["symbol"]:
                    continue
                instrument_id = int(row["instrument_id"])
                instrument_ids.add(instrument_id)
                if instrument_id != spec["instrument_id"]:
                    raise ValueError(f"{name} has unexpected instrument ID for {spec['symbol']}")
                if int(row["rtype"]) != 33 or int(row["publisher_id"]) != 1:
                    raise ValueError(f"{name} has unexpected record type/publisher")
                bar = {key: float(row[key]) for key in ("open", "high", "low", "close", "volume")}
                _validate_bar(bar, name, stamp)
                if minute in by_date.setdefault(d, {}):
                    raise ValueError(f"duplicate selected minute {d} {minute}")
                by_date[d][minute] = bar
                timestamp_order.append(stamp)
        _check_order(timestamp_order, name)
        if instrument_ids != {spec["instrument_id"]}:
            raise ValueError(f"{name} does not resolve to one frozen contract instrument")
        return _make_sessions(expected_dates, by_date, name, {
            "url": spec["url"],
            "sha256": spec["sha256"],
            "bytes": spec["bytes"],
            "etag": spec["etag"],
            "symbol": spec["symbol"],
            "instrument_id": spec["instrument_id"],
            "rtype": 33,
            "publisher_id": 1,
            "requested_dates": expected_dates,
        })
    finally:
        temp.cleanup()


def _check_order(stamps: list[datetime], source: str) -> None:
    if stamps != sorted(stamps) or len(stamps) != len(set(stamps)):
        raise ValueError(f"selected timestamps are not unique and chronological in {source}")


def _bar_list(by_minute: dict[int, dict], minutes: Iterable[int]) -> list[dict]:
    return [
        {"minute": minute, **by_minute[minute].copy()}
        for minute in sorted(by_minute)
        if minute in minutes
    ]


def _make_sessions(dates: list[str], by_date: dict[str, dict[int, dict]], source_name: str, base_receipt: dict) -> tuple[list[dict], dict]:
    sessions: list[dict] = []
    per_date: dict[str, dict] = {}
    for d in dates:
        minutes = by_date.get(d, {})
        rth_minutes = sorted(m for m in minutes if RTH_START <= m <= RTH_END)
        pre_minutes = sorted(m for m in minutes if PRE_START <= m <= PRE_END)
        rth_count = len(rth_minutes)
        pre_count = len(pre_minutes)
        rth_exact = rth_count == 390 and rth_minutes == list(range(RTH_START, RTH_END + 1))
        pre_ok = pre_count >= MIN_PRE_MINUTES and PRE_END in minutes
        included = bool(rth_exact and pre_ok)
        if not rth_exact:
            reason = "rth_not_exact_390"
        elif not pre_ok:
            reason = "premarket_below_189_or_missing_0929"
        else:
            reason = "included"
        per_date[d] = {
            "rth_minutes": rth_count,
            "rth_complete": rth_exact,
            "premarket_minutes": pre_count,
            "premarket_missing_minutes": 210 - pre_count,
            "has_0929": PRE_END in minutes,
            "included": included,
            "reason": reason,
        }
        if included:
            sessions.append({
                "date": d,
                "pre": _bar_list(minutes, range(PRE_START, PRE_END + 1)),
                "rth": _bar_list(minutes, range(RTH_START, RTH_END + 1)),
            })
    receipt = {
        "source": source_name,
        **base_receipt,
        "requested_dates": dates,
        "included_dates": [session["date"] for session in sessions],
        "excluded_dates": {d: item for d, item in per_date.items() if not item["included"]},
        "date_counts": per_date,
        "requested_date_count": len(dates),
        "included_date_count": len(sessions),
        "rth_full_dates": sum(item["rth_complete"] for item in per_date.values()),
    }
    return sessions, receipt


def load(name: str, market_dir: str | Path = "/workspace/work/market") -> tuple[list[dict], dict]:
    """Return exposed sessions and JSON-safe provenance/coverage.

    Each included session has `date`, `pre` (observed bars in 06:00–09:29 ET),
    and `rth` (390 exact bars in 09:30–15:59 ET). Premarket gaps are omitted
    rather than filled. Quarterly source bytes are downloaded to a temporary
    directory, verified against frozen receipts, and removed before return.
    """
    if name not in {"external", "z3", "z4"}:
        raise ValueError("name must be one of: external, z3, z4")
    if name == "external":
        return _read_external(Path(market_dir).resolve())
    return _read_quarter(name)
