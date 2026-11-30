#!/usr/bin/env python3
"""Independent reconstruction of the preregistered MNQH4 range trial.

This verifier intentionally does not import the experiment forecasting or scoring
modules. It builds the clock templates and forecasts directly from the frozen
adaptive_protocol.md and verifies the published row-level ledger and bootstrap.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


EXPECTED_SHA256 = "9835c5503a7eac9a82230da178cfe059d6084bb3e9030aa52e189ea99739651a"
HOLIDAYS = {"2024-01-15", "2024-02-19"}
MINUTE_GRID = np.arange(570, 960)  # 09:30 through 15:59, ET clock minutes
ISSUE_CLOCKS = np.arange(600, 937, 12)  # 10:00 through 15:36 inclusive
DELAY_MINUTES = (1, 2)  # next-open and one-extra-minute modeled fills


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def source_sessions(path: Path) -> tuple[dict[str, pd.DataFrame], dict]:
    raw = pd.read_csv(path)
    file_rows = int(len(raw))
    required = {"timestamp", "rtype", "publisher_id", "instrument_id", "open", "high", "low", "close", "volume", "symbol"}
    if not required.issubset(raw.columns):
        raise AssertionError(f"source missing columns: {sorted(required - set(raw.columns))}")
    # The archive contains other quarter contracts and rolls; select the named
    # MNQH4 contract before constructing the protocol's Jan–Feb panel.
    raw = raw.loc[raw["symbol"] == "MNQH4"].copy()
    contract_rows = int(len(raw))
    if set(raw["instrument_id"].dropna().unique()) != {7101}:
        raise AssertionError("source includes unexpected MNQH4 instrument ID")
    if set(raw["rtype"].dropna().unique()) != {33} or set(raw["publisher_id"].dropna().unique()) != {1}:
        raise AssertionError("source record type / publisher mismatch")
    ts = pd.to_datetime(raw["timestamp"], utc=True).dt.tz_convert("America/New_York")
    raw = raw.assign(_ts=ts, _date=ts.dt.strftime("%Y-%m-%d"), _clock=ts.dt.hour * 60 + ts.dt.minute)
    raw = raw.loc[(raw["_date"] >= "2024-01-02") & (raw["_date"] <= "2024-02-29")]
    raw = raw.loc[raw["_clock"].between(570, 959)]
    requested_rth_rows = int(len(raw))
    sessions: dict[str, pd.DataFrame] = {}
    coverage: dict[str, dict] = {}
    tick = 0.25
    for date, group in raw.groupby("_date", sort=True):
        group = group.sort_values("_ts")
        # Keep the two early-close holiday fragments as excluded coverage records.
        if date in HOLIDAYS:
            coverage[date] = {"bars": int(len(group)), "status": "excluded_cash_holiday"}
            continue
        expected = np.arange(570, 960)
        if len(group) != 390 or not np.array_equal(group["_clock"].to_numpy(), expected):
            coverage[date] = {"bars": int(len(group)), "status": "incomplete_or_duplicate"}
            continue
        for col in ["open", "high", "low", "close"]:
            a = group[col].to_numpy(dtype=float)
            if not np.isfinite(a).all() or not np.allclose(a / tick, np.round(a / tick), atol=1e-8):
                raise AssertionError(f"bad price field {col} on {date}")
        if np.any(group["high"].to_numpy() < group[["open", "close", "low"]].max(axis=1).to_numpy()):
            raise AssertionError(f"bad high OHLC bound on {date}")
        if np.any(group["low"].to_numpy() > group[["open", "close", "high"]].min(axis=1).to_numpy()):
            raise AssertionError(f"bad low OHLC bound on {date}")
        if not np.isfinite(group["volume"].to_numpy(dtype=float)).all() or np.any(group["volume"].to_numpy() < 0):
            raise AssertionError(f"bad volume on {date}")
        sessions[date] = group.reset_index(drop=True)
        coverage[date] = {"bars": 390, "status": "admitted_complete"}
    return sessions, {
        "coverage": coverage,
        "file_rows": file_rows,
        "contract_rows": contract_rows,
        "requested_rth_rows": requested_rth_rows,
    }


def realized_spans(day: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Return log future 12-minute max-high/min-low span and minute log ranges."""
    high = day["high"].to_numpy(dtype=float)
    low = day["low"].to_numpy(dtype=float)
    minute_log = np.log(np.maximum(high - low, 0.25))
    # Positions in a session start at 09:30; issue clock is an ET wall-clock minute.
    pos = ISSUE_CLOCKS - 570
    targets = np.empty((len(ISSUE_CLOCKS), 2), dtype=float)
    for j, p in enumerate(pos):
        for delay_idx, fill_offset in enumerate(DELAY_MINUTES):
            lo = p + fill_offset
            # Twelve held bars: the fill bar plus the next eleven bars.
            hi = lo + 12
            width = max(float(high[lo:hi].max() - low[lo:hi].min()), 0.25)
            targets[j, delay_idx] = np.log(width)
    return targets, minute_log


def reconstruct(sessions: dict[str, pd.DataFrame]) -> pd.DataFrame:
    dates = sorted(sessions)
    if len(dates) != 41:
        raise AssertionError(f"expected 41 complete non-holiday sessions; got {len(dates)}")
    future_template: np.ndarray | None = None  # issue-clock x delay
    minute_template: np.ndarray | None = None  # session minute
    rows = []
    for day_i, date in enumerate(dates):
        targets, minute_log = realized_spans(sessions[date])
        if day_i >= 5:
            assert future_template is not None and minute_template is not None
            for j, clock in enumerate(ISSUE_CLOCKS):
                session_pos = int(clock - 570)
                # The latest completed minute is the issue-clock minute itself.
                prior_24 = minute_log[session_pos - 23:session_pos + 1]
                if len(prior_24) != 24:
                    raise AssertionError("not enough completed minute bars for local residual")
                speed = float(np.mean(prior_24 - minute_template[session_pos - 23:session_pos + 1]))
                # The local-only control is the trailing 12-bar realized span,
                # ending on the issue minute and independent of fill delay.
                p = session_pos
                local_span = float(np.log(max(
                    float(sessions[date]["high"].to_numpy(dtype=float)[p - 11:p + 1].max()
                          - sessions[date]["low"].to_numpy(dtype=float)[p - 11:p + 1].min()),
                    0.25,
                )))
                for delay_idx in range(2):
                    clock_log = float(future_template[j, delay_idx])
                    phase_log = clock_log + 0.75 * speed
                    rows.append({
                        "date": date,
                        "minute": int(clock),
                        "delay": delay_idx,
                        "prior_days": day_i,
                        "clock": clock_log,
                        "local": local_span,
                        "blend": (clock_log + local_span) / 2,
                        "phase": phase_log,
                        "speed": speed,
                        "realized": float(targets[j, delay_idx]),
                    })
        # Mature the day's labels only after all its forecasts have been issued.
        if future_template is None:
            future_template = targets.copy()
            minute_template = minute_log.copy()
        else:
            future_template = (7.0 * future_template + targets) / 8.0
            minute_template = (7.0 * minute_template + minute_log) / 8.0
    return pd.DataFrame(rows)


def circular_block_ci(daily: np.ndarray, draws: int = 10_000, seed: int = 1130) -> list[float]:
    """Five-session circular moving-block bootstrap of paired session differences."""
    n = len(daily)
    rng = np.random.default_rng(seed)
    block_count = int(np.ceil(n / 5))
    offsets = np.arange(5)
    means = np.empty(draws, dtype=float)
    for b in range(draws):
        starts = rng.integers(0, n, size=block_count)
        ix = ((starts[:, None] + offsets[None, :]) % n).reshape(-1)[:n]
        means[b] = daily[ix].mean()
    return [float(x) for x in np.quantile(means, [0.025, 0.975])]


def summarize(rebuilt: pd.DataFrame) -> dict:
    daily = rebuilt.groupby("date", sort=True)
    out = {}
    for delay in (0, 1):
        part = rebuilt.loc[rebuilt["delay"] == delay].copy()
        squared = {name: (part[name] - part["realized"]) ** 2 for name in ["phase", "clock", "local", "blend"]}
        part = part.assign(**{f"se_{k}": v for k, v in squared.items()})
        means = part.groupby("date", sort=True)[[f"se_{k}" for k in squared]].mean()
        item = {"n": int(len(part)), "dates": int(len(means)), "errors": {k: float(part[f"se_{k}"].mean()) for k in squared}}
        deltas = {}
        for baseline in ("clock", "local"):
            d = (means["se_phase"] - means[f"se_{baseline}"]).to_numpy(dtype=float)
            deltas[baseline] = {"mean": float(d.mean()), "ci": circular_block_ci(d)}
        out[str(delay)] = {**item, "delta": deltas}
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path("/workspace/work/market/MNQH4-q1.csv"))
    parser.add_argument("--published", type=Path, default=Path(__file__).parent / "results/mnqh4/range_forecasts.csv.gz")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "results/mnqh4/verification.json")
    args = parser.parse_args()
    got_hash = sha256(args.source)
    if got_hash != EXPECTED_SHA256:
        raise AssertionError(f"source hash mismatch: {got_hash}")
    sessions, admission = source_sessions(args.source)
    rebuilt = reconstruct(sessions)
    published = pd.read_csv(args.published)
    keys = ["date", "minute", "delay"]
    merged = rebuilt.merge(published, on=keys, how="outer", suffixes=("_reconstructed", "_published"), indicator=True)
    if not (merged["_merge"] == "both").all():
        raise AssertionError("predicted/realized ledger row keys mismatch")
    fields = ["prior_days", "clock", "local", "blend", "phase", "speed", "realized"]
    field_diff = {}
    for field in fields:
        a = merged[f"{field}_reconstructed"].to_numpy(dtype=float)
        b = merged[f"{field}_published"].to_numpy(dtype=float)
        delta = np.abs(a - b)
        field_diff[field] = {"max_abs": float(delta.max()), "n_exact_1e_10": int(np.sum(delta <= 1e-10))}
        if delta.max() > 1e-9:
            raise AssertionError(f"{field} mismatch max {delta.max()}")
    independent = summarize(rebuilt)
    frozen = json.loads((Path(__file__).parent / "results/mnqh4/range.json").read_text())
    result_checks = {}
    for delay in ("0", "1"):
        result_checks[delay] = {}
        for metric in ["n", "dates"]:
            result_checks[delay][metric] = independent[delay][metric] == frozen[delay][metric]
        for metric in ["phase", "clock", "local", "blend"]:
            result_checks[delay][f"mse_{metric}"] = abs(
                independent[delay]["errors"][metric] - frozen[delay]["errors"][metric]
            ) <= 1e-12
        for baseline in ("clock", "local"):
            result_checks[delay][f"delta_{baseline}"] = (
                abs(independent[delay]["delta"][baseline]["mean"] - frozen[delay]["delta"][baseline]["mean"]) <= 1e-12
                and np.allclose(independent[delay]["delta"][baseline]["ci"], frozen[delay]["delta"][baseline]["ci"], atol=1e-12, rtol=0)
            )
    if not all(v for row in result_checks.values() for v in row.values()):
        raise AssertionError("independent aggregate result differs from frozen result")
    report = {
        "source_sha256": got_hash,
        "input_file_rows": admission["file_rows"],
        "mnqh4_source_rows": admission["contract_rows"],
        "requested_window_rth_rows": admission["requested_rth_rows"],
        "complete_sessions": len(sessions),
        "excluded_dates": {date: value["bars"] for date, value in admission["coverage"].items() if value["status"] != "admitted_complete"},
        "coverage_counts": {
            "complete_390_bar_sessions": len(sessions),
            "excluded_incomplete_or_holidays": sum(value["status"] != "admitted_complete" for value in admission["coverage"].values()),
            "scored_dates_after_5_session_warmup": int(independent["0"]["dates"]),
        },
        "forecast_rows": int(len(rebuilt)),
        "forecast_rows_per_delay": {str(d): int((rebuilt.delay == d).sum()) for d in (0, 1)},
        "row_ledger_match": True,
        "field_differences": field_diff,
        "independent_scores": independent,
        "frozen_result_checks": result_checks,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
