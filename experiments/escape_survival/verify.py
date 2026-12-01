"""Rebuild fills and daily dollars from the published decision ledger and vendor opens."""
import argparse
import json
from pathlib import Path
import pandas as pd
from experiments.auction_memory.contract import load_contract

def verify(source, out):
    receipt = json.loads((out/"admission.json").read_text())["receipt"]
    bars, _, _ = load_contract(source, receipt["requested_start"], receipt["requested_end"],
                               receipt["symbol"], receipt["sha256"])
    tape = pd.DataFrame(bars).set_index(["date", "minute"])
    events = pd.read_csv(out/"decisions.csv.gz")
    trades = pd.read_csv(out/"trades.csv.gz")
    days = pd.read_csv(out/"days.csv.gz")
    for e in events.itertuples():
        closes = [tape.at[(e.date, m), "close"] for m in range(e.signal+1, e.decision+1)]
        assert len(closes) == 6 and (max(closes) < e.center) == e.survived
    for (rule, delay, cost), book in trades.groupby(["rule", "delay", "cost"]):
        selected = events if rule == "clock_control" else events[events.survived]
        assert list(zip(book.date, book.signal_minute)) == list(zip(selected.date, selected.decision))
        for t in book.itertuples():
            assert t.side == -1 and t.entry_minute == t.signal_minute + 1 + delay
            assert t.exit_minute == t.entry_minute + 18
            entry, exit_ = (tape.at[(t.date,m),"open"] for m in (t.entry_minute,t.exit_minute))
            assert (entry,exit_) == (t.entry_price,t.exit_price)
            assert t.pnl == 2*(entry-exit_) - cost
        daily = days.query("rule == @rule and delay == @delay and cost == @cost").set_index("date")
        assert (book.groupby("date").pnl.sum().reindex(daily.index,fill_value=0) == daily.pnl).all()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    verify(args.source, args.out)
