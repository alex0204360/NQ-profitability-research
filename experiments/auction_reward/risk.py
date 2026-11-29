"""Measure fixed-entry exit-policy risk against the original capacity replay."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.hold_work.metrics import (
    COSTS, USD_PER_POINT, drawdown_bounds, normalize_trades, paired_effects,
)

KEY = ["source", "delay", "trade_id"]
OHLC = ["open", "low", "high", "close"]
POLICIES = {"joint": "joint_exit", "price": "price_exit", "pooled": "pooled_exit"}


def tag_source(frame):
    return frame.assign(source=np.where(frame.panel.eq("external"), "external60", "discovery40"))


def read_decisions(path, original):
    decisions = pd.read_csv(path).set_index(KEY, verify_integrity=True)
    if not decisions.index.isin(original.index).all():
        raise ValueError("Decision is missing from the original capacity book")

    parent = original.loc[decisions.index]
    pd.testing.assert_series_equal(decisions.date, parent.date)
    pd.testing.assert_series_equal(
        pd.to_datetime(decisions.original_exit_time, utc=True), parent.exit_time, check_names=False,
    )
    np.testing.assert_array_equal(decisions.original_exit_price, parent.exit)

    decisions["next_executable_time"] = pd.to_datetime(decisions.next_executable_time, utc=True)
    local_fill = decisions.next_executable_time.dt.tz_convert("America/New_York").dt.strftime("%H:%M")
    executable = (decisions.next_executable_price.notna() & local_fill.notna()
                  & local_fill.fillna("").lt("15:55"))
    directions = parent.side.map({"long": 1, "short": -1})
    hold_pts = (directions * (parent.exit - decisions.next_executable_price)).where(executable)
    np.testing.assert_allclose(hold_pts, decisions.realized_hold_pts, rtol=0, atol=1e-9)
    if not (
        parent.loc[executable, "entry_time"].lt(decisions.loc[executable, "next_executable_time"])
        & parent.loc[executable, "exit_time"].ge(decisions.loc[executable, "next_executable_time"])
    ).all():
        raise ValueError("Executable alternative is outside the original position")

    return decisions, executable


def replace_exits(original, decisions):
    ledger = original.copy()
    ledger.loc[decisions.index, "exit_time"] = decisions.next_executable_time
    ledger.loc[decisions.index, "exit"] = decisions.next_executable_price
    direction = ledger.side.map({"long": 1, "short": -1})
    ledger["gross_usd"] = USD_PER_POINT * direction * (ledger.exit - ledger.entry)
    expected_gain = -USD_PER_POINT * decisions.realized_hold_pts.sum()
    np.testing.assert_allclose((ledger.gross_usd - original.gross_usd).sum(), expected_gain)
    return ledger.reset_index()


def risk(ledger, tape, cost):
    realized, rows = 0.0, []
    previous_exit = tape.index[0]
    for trade in ledger.sort_values("entry_time").itertuples(index=False):
        if trade.entry_time < previous_exit:
            raise ValueError("Fixed ledger has overlapping positions")
        start = tape.index.get_loc(trade.entry_time)
        finish = tape.index.get_loc(trade.exit_time)
        if finish <= start or tape.open.iat[start] != trade.entry or tape.open.iat[finish] != trade.exit:
            raise ValueError("Ledger execution does not match the OHLC open")
        direction = 1 if trade.side == "long" else -1
        points = tape.iloc[start:finish][OHLC].to_numpy() - trade.entry
        marks = realized - cost / 2 + USD_PER_POINT * direction * points
        for open_, low, high, close in marks:
            rows.append((open_, min(low, high), max(low, high), close, True))
        pre_exit = realized + trade.gross_usd - cost / 2
        realized = pre_exit - cost / 2
        rows.extend([(pre_exit,) * 4 + (False,), (realized,) * 4 + (True,)])
        previous_exit = trade.exit_time
    np.testing.assert_allclose(realized, (ledger.gross_usd - cost).sum(), rtol=0, atol=1e-9)
    return drawdown_bounds(pd.DataFrame(rows, columns=[*OHLC, "is_close"]))


def run(experiments, output):
    paths = {
        "original_trades": experiments / "capacity/results/trades.csv.gz",
        "market_tape": experiments / "capacity/results/scores.csv.gz",
        "decisions": experiments / "auction_reward/results/decisions.csv.gz",
    }
    original = tag_source(pd.read_csv(paths["original_trades"]).query("model == 'original'").copy())
    for field in ("entry_time", "exit_time"):
        original[field] = pd.to_datetime(original[field], utc=True)
    original = original.set_index(KEY, verify_integrity=True)
    tape = tag_source(pd.read_csv(paths["market_tape"], usecols=["panel", "bar_start", *OHLC]))
    tape["bar_start"] = pd.to_datetime(tape.bar_start, utc=True)
    tapes = {
        source: group.set_index("bar_start", verify_integrity=True)[OHLC].sort_index()
        for source, group in tape.groupby("source")
    }

    decisions, executable = read_decisions(paths["decisions"], original)
    models = {"original": original.reset_index()}
    selected = {}
    for name, flag in POLICIES.items():
        if not pd.api.types.is_bool_dtype(decisions[flag].dtype):
            raise ValueError(f"Expected a Boolean action column for {name}")
        selected[name] = decisions.loc[executable & decisions[flag]]
    selected["always_exit"] = decisions.loc[executable]
    for name, edits in selected.items():
        models[name] = replace_exits(original, edits)

    report = {}
    for (source, delay), base in models["original"].groupby(["source", "delay"]):
        normalized = normalize_trades(base)
        cell = report.setdefault(source, {})[str(delay)] = {}
        for name, ledger in models.items():
            trades = ledger.loc[ledger.source.eq(source) & ledger.delay.eq(delay)]
            effects = paired_effects(normalized, normalize_trades(trades))
            model = cell[name] = {
                "trades": effects["entries"],
                "selected_with_executable_price": (
                    int(((selected[name].index.get_level_values("source") == source)
                         & (selected[name].index.get_level_values("delay") == delay)).sum())
                    if name in selected else 0
                ),
                "changed_exits": effects["changed_exit_count"],
                "positive_effect_count": effects["positive_effect_count"],
                "negative_effect_count": effects["negative_effect_count"],
                "gross_improvement_usd": effects["costs"]["6"]["net_improvement"],
                "top_three_improvements_share": effects["top_gain_share"]["3"],
                "without_three_best_improvements_usd": effects["leave_best_trade_out"]["3"],
                "costs": {},
            }
            for cost in COSTS:
                net = trades.gross_usd - cost
                model["costs"][str(cost)] = {
                    **effects["costs"][str(cost)],
                    "candidate_net_without_three_best_trades_usd": float(
                        net.sum() - net.nlargest(3).clip(lower=0).sum()
                    ),
                    **risk(trades, tapes[source], cost),
                }

    result = {
        "inputs_sha256": {label: hashlib.sha256(path.read_bytes()).hexdigest()
                          for label, path in paths.items()},
        "results": report,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiments", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.experiments, args.output)
