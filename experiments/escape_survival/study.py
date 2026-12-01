"""Replay the frozen six-close survival rule on complete finalized MNQ sessions."""
import argparse
import hashlib
import json
from itertools import groupby
from pathlib import Path

from experiments.auction_memory.contract import load_contract
from experiments.auction_memory.engine import simulate
from experiments.auction_memory.escape import Escape
from experiments.auction_memory.run import bounds, table

WAIT = 6
HOLD = 18
URL = ("https://www.kaggle.com/api/v1/datasets/download/brandenmorris/"
       "mnq-1m-q4-2022-q4-2025-ts-ohlcv-sym/mnq-1m%2Fmnq-q2-2024.csv?datasetVersionNumber=1")


class Decision:
    def __init__(self):
        self.escape = Escape()
        self.pending = None

    def step(self, bar):
        event = self.escape.step(bar)
        if event and event["pulse"] == -1:
            self.pending = dict(signal=bar["minute"], center=event["center"], survived=True)
        pending = self.pending
        if pending and bar["minute"] > pending["signal"]:
            pending["survived"] &= bar["close"] < pending["center"]
            if bar["minute"] == pending["signal"] + WAIT:
                self.pending = None
                return dict(date=bar["date"], decision=bar["minute"], **pending)
        return None


def run(bars, out):
    out.mkdir(parents=True, exist_ok=True)
    decision = Decision()
    events, signals = [], {"survival": [], "clock_control": []}
    for _, session in groupby(bars, key=lambda b: b["date"]):
        day = list(session)
        for bar in day:
            event = decision.step(bar)
            if event:
                events.append(event)
            signals["clock_control"].append(-int(bool(event)))
            signals["survival"].append(-int(bool(event and event["survived"])))
        decision.escape.scale.finish(day)
    table(out / "decisions.csv.gz", events)
    rows, trades, daily = [], [], []
    for delay in (0, 1):
        for cost in (3, 6, 9):
            pnls = {}
            for rule, pulses in signals.items():
                result = simulate(bars, pulses, delay, cost, signal_window=(600, 922), hold_minutes=HOLD)
                tag = dict(rule=rule, delay=delay, cost=cost)
                trades.extend({**t, **tag} for t in result["trades"])
                # First five sessions initialize clock memory and cannot issue a trade.
                days = result["daily"][5:]
                daily.extend({**d, **tag} for d in days)
                pnls[rule] = [d["pnl"] for d in days]
                rows.append(dict(**tag, **result["summary"], dates=len(days),
                                 active=sum(d["n"] > 0 for d in days),
                                 without_best_three=sum(sorted(pnls[rule])[:-3]),
                                 daily_mean_ci=bounds(pnls[rule])))
            delta = [a-b for a,b in zip(pnls["survival"], pnls["clock_control"])]
            rows[-2].update(paired_net=sum(delta), paired_daily_ci=bounds(delta))
    table(out / "days.csv.gz", daily)
    table(out / "trades.csv.gz", trades)
    passed = all(r["active"] >= 10 and r["n"] >= 15 and r["dates"] >= 30
                 and r["drawdown_upper"] <= 1500 and r["net"] > 0
                 and r["without_best_three"] > 0 and r["daily_mean_ci"][0] > 0
                 and r["paired_daily_ci"][0] > 0
                 for r in rows if r["rule"] == "survival" and r["cost"] == 9)
    (out / "score.json").write_text(json.dumps(dict(passed=passed, rows=rows), indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.source.stat().st_size != 7508099:
        raise ValueError("File size differs from published v1 metadata")
    digest = hashlib.sha256(args.source.read_bytes()).hexdigest()
    bars, coverage, receipt = load_contract(args.source, "2024-04-01", "2024-05-31", "MNQM4", digest)
    bars = [b for b in bars if b["date"] != "2024-05-27"]
    coverage["2024-05-27"]["admission"] = False
    args.out.mkdir(parents=True, exist_ok=True)
    receipt.update(url=URL, path=args.source.name, returned_bars=len(bars),
                   returned_sessions=len(bars)//390, bytes=args.source.stat().st_size)
    (args.out/"admission.json").write_text(json.dumps(dict(receipt=receipt, coverage=coverage), indent=2)+"\n")
    run(bars, args.out)
