"""Fixed-entry dollar attribution and drawdown for exit-saturation policies."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.hold_work.metrics import COSTS, USD_PER_POINT, drawdown_bounds

POLICIES = {"pooled": "pooled", "clipped": "clipped", "tail": "tail"}
OHLC = ["open", "low", "high", "close"]


def _stamp(series):
    return pd.to_datetime(series, utc=True)


def _risk(ledger: pd.DataFrame, tape: pd.DataFrame, cost: int) -> dict:
    """Rebuild the cumulative fixed-entry equity OHLC, including fee events."""
    events = []
    realized = 0.0
    position = None
    for date, day in tape.groupby("date", sort=True):
        trades = ledger.loc[ledger.date.astype(str).eq(str(date))].sort_values("entry_time")
        entries = {row.entry_time: row for row in trades.itertuples(index=False)}
        for stamp, bar in day.sort_values("bar_start").set_index("bar_start").iterrows():
            if position is not None and stamp == position.exit_time:
                if float(bar.open) != float(position.exit):
                    raise ValueError(f"Exit open mismatch at {stamp}")
                gross = USD_PER_POINT * position.sign * (position.exit - position.entry)
                before_fee = realized + gross - cost / 2
                events.extend([(before_fee,) * 4 + (False,), (before_fee - cost / 2,) * 4 + (True,)])
                realized += gross - cost
                position = None
            if stamp in entries:
                if position is not None:
                    raise ValueError(f"Overlapping fixed entries at {stamp}")
                row = entries[stamp]
                if float(bar.open) != float(row.entry):
                    raise ValueError(f"Entry open mismatch at {stamp}")
                position = row
            if position is None:
                events.append((realized,) * 4 + (True,))
            else:
                marks = realized - cost / 2 + USD_PER_POINT * position.sign * (
                    np.array([bar.open, bar.low, bar.high, bar.close]) - position.entry
                )
                events.append((float(marks[0]), float(min(marks[1:3])),
                               float(max(marks[1:3])), float(marks[3]), True))
        if position is not None:
            raise ValueError(f"Position left open at end of {date}")
    return drawdown_bounds(pd.DataFrame(events, columns=["open", "low", "high", "close", "is_close"]))


def _policy_ledger(base: pd.DataFrame, decisions: pd.DataFrame, score: str | None,
                   opens: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    ledger = base.copy()
    ledger["_key"] = ledger.panel.astype(str) + "|" + ledger.delay.astype(str) + "|" + ledger.trade_id.astype(str)
    ledger = ledger.set_index("_key", verify_integrity=True)
    selected = (decisions if score is None else
                decisions.iloc[0:0] if score == "__none__" else
                decisions.loc[decisions[score].gt(0)])
    changes = []
    for row in selected.itertuples(index=False):
        tid = row.trade_id
        key_id = f"{row.panel}|{row.delay}|{tid}"
        if key_id not in ledger.index:
            raise ValueError(f"Decision trade missing from original ledger: {key_id}")
        ext_time = pd.Timestamp(row.extended_time)
        if ext_time.tzinfo is None:
            ext_time = ext_time.tz_localize("UTC")
        ext_time = ext_time.tz_convert("UTC")
        key = (row.panel, str(row.date), ext_time)
        if pd.isna(row.extended_price):
            continue
        if key not in opens:
            raise ValueError(f"No OHLC open for extension {key}")
        if float(opens[key]) != float(row.extended_price):
            raise ValueError(f"Extended price disagrees with OHLC at {ext_time}")
        original_time = pd.Timestamp(row.original_time)
        if original_time.tzinfo is None:
            original_time = original_time.tz_localize("UTC")
        original_time = original_time.tz_convert("UTC")
        if ledger.at[key_id, "exit_time"] != original_time or float(ledger.at[key_id, "exit"]) != float(row.original_price):
            raise ValueError(f"Decision original fill disagrees with trade ledger: {tid}")
        ledger.at[key_id, "exit_time"] = ext_time
        ledger.at[key_id, "exit"] = float(row.extended_price)
        changes.append({"trade_id": tid, "delta_usd": float(2 * ledger.at[key_id, "sign"] *
                       (float(row.extended_price) - float(row.original_price))), "gap": bool(row.gap)})
    return ledger.reset_index(), pd.DataFrame(changes)


def _attribute(base, candidate, changes):
    join_keys = ["panel", "delay", "trade_id"]
    merged = base[join_keys + ["gross_usd"]].merge(
        candidate[join_keys + ["gross_usd"]], on=join_keys, suffixes=("_base", "_candidate"),
        validate="one_to_one")
    merged["delta"] = merged.gross_usd_candidate - merged.gross_usd_base
    delta = merged.delta
    positive = delta.clip(lower=0)
    top3 = positive.nlargest(3).sum()
    result = {
        "changed_trades": int(delta.ne(0).sum()),
        "gross_improvement_usd": float(delta.sum()),
        "without_three_largest_savings_usd": float(delta.sum() - top3),
        "top_three_savings_usd": [float(x) for x in positive.nlargest(3)],
        "gap_fills": int(changes.gap.sum()) if len(changes) else 0,
        "attribution_by_cost": {},
    }
    for cost in COSTS:
        original_net = merged.gross_usd_base - cost
        winners, losers = original_net.gt(0), original_net.lt(0)
        result["attribution_by_cost"][str(cost)] = {
            "original_winners": int(winners.sum()), "original_losers": int(losers.sum()),
            "original_breakeven": int((~(winners | losers)).sum()),
            "winner_net_change_usd": float(delta[winners].sum()),
            "loser_net_change_usd": float(delta[losers].sum()),
            "breakeven_net_change_usd": float(delta[~(winners | losers)].sum()),
            "winner_gains_added_usd": float(delta[winners].clip(lower=0).sum()),
            "winner_gains_surrendered_usd": float(-delta[winners].clip(upper=0).sum()),
            "loser_losses_saved_usd": float(delta[losers].clip(lower=0).sum()),
            "loser_losses_added_usd": float(-delta[losers].clip(upper=0).sum()),
        }
    return result


def run(experiments: Path, output: Path) -> dict:
    base_dir = experiments / "capacity/results"
    decision_path = experiments / "exit_saturation/results/decisions.csv.gz"
    trades_path = base_dir / "trades.csv.gz"
    tape_path = base_dir / "scores.csv.gz"
    decisions = pd.read_csv(decision_path)
    original = pd.read_csv(trades_path).query("model == 'original'").copy()
    original["entry_time"] = _stamp(original.entry_time)
    original["exit_time"] = _stamp(original.exit_time)
    original["date"] = original.date.astype(str)
    original["sign"] = original.side.map({"long": 1, "short": -1})
    if original.sign.isna().any() or original.duplicated(["panel", "delay", "trade_id"]).any():
        raise ValueError("Invalid original one-MNQ ledger")
    original["gross_usd"] = USD_PER_POINT * original.sign * (original.exit - original.entry)
    decisions["original_time"] = _stamp(decisions.original_time)
    decisions["extended_time"] = _stamp(decisions.extended_time)
    tape = pd.read_csv(tape_path, usecols=["bar_start", "date", "panel", *OHLC])
    tape["bar_start"] = _stamp(tape.bar_start)
    tape["date"] = tape.date.astype(str)
    opens = {(row.panel, str(row.date), row.bar_start): row.open for row in tape.itertuples(index=False)}

    report = {}
    sources = sorted(decisions.source.unique())
    for source in sources:
        panels = sorted(decisions.loc[decisions.source.eq(source), "panel"].unique())
        for delay in sorted(decisions.loc[decisions.source.eq(source), "delay"].unique()):
            d = decisions.loc[decisions.source.eq(source) & decisions.delay.eq(delay)].copy()
            base = original.loc[original.panel.isin(panels) & original.delay.eq(delay)].copy()
            if set(d.trade_id) - set(base.trade_id):
                raise ValueError(f"Decision rows do not map to original ledger: {source} delay {delay}")
            base = base.sort_values(["date", "entry_time"]).reset_index(drop=True)
            # An extension must finish no later than the next original entry.
            next_entry = {}
            for _, group in base.groupby("date", sort=False):
                group = group.sort_values("entry_time")
                vals = list(group.itertuples(index=False))
                for i, trade in enumerate(vals):
                    next_entry[(trade.panel, trade.delay, trade.trade_id)] = vals[i + 1].entry_time if i + 1 < len(vals) else None
            overlap_exceptions = []
            for row in d.itertuples(index=False):
                following = next_entry.get((row.panel, row.delay, row.trade_id))
                if pd.notna(row.extended_time) and following is not None and row.extended_time > following:
                    overlap_exceptions.append(row.trade_id)
            if overlap_exceptions:
                raise ValueError(f"Extended positions overlap next original entry: {overlap_exceptions[:5]}")

            cell = {"original_trades": len(base), "decision_rows": len(d),
                    "extension_overlap_check": {"checked": len(d),
                                                "exceptions": overlap_exceptions}, "policies": {}}
            local_tape = tape.loc[tape.panel.isin(panels)].copy()
            for policy, score in [("original", "__none__"), ("zero", "zero"),
                                  ("pooled", "pooled"), ("clipped", "clipped"),
                                  ("tail", "tail"), ("always", None)]:
                cand, changes = _policy_ledger(base, d, score, opens)
                cand["gross_usd"] = USD_PER_POINT * cand.sign * (cand.exit - cand.entry)
                cand = cand.sort_values("entry_time").reset_index(drop=True)
                attr = _attribute(base, cand, changes)
                model = {**attr, "costs": {}}
                for cost in COSTS:
                    model["costs"][str(cost)] = {
                        "net_usd": float((cand.gross_usd - cost).sum()),
                        "net_increment_vs_original_usd": float((cand.gross_usd - base.gross_usd).sum()),
                        **_risk(cand, local_tape, cost),
                    }
                cell["policies"][policy] = model
            report.setdefault(source, {})[str(delay)] = cell
    result = {
        "inputs_sha256": {str(p.relative_to(experiments)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in (decision_path, trades_path, tape_path)},
        "results": report,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiments", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.experiments, args.output)
