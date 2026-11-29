"""Evaluate the locked 2023 contract study after independent source admission."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.capacity.neuron import encode
from experiments.capacity.run import simulate
from experiments.hold_work.metrics import normalize_trades, equity_events, drawdown_bounds
from experiments.local_warning.stream import ReservoirWarning
from experiments.reversal_hazard.neuron import Hazard
from experiments.reversal_hazard.run import issue, statistics, MODELS
from .audit import audit, kaggle, FIELDS


def complete_sessions(tape):
    tape = tape.tz_convert("America/New_York")
    scheduled = pd.bdate_range("2023-10-02","2023-11-10")
    assert len(scheduled) == 30
    coverage, sessions = {}, {}
    for date in scheduled:
        start = date.tz_localize("America/New_York")+pd.Timedelta(hours=9,minutes=30)
        clock = pd.date_range(start,periods=390,freq="min")
        bars = tape.loc[tape.index.isin(clock),FIELDS]
        label = date.date().isoformat()
        finite = np.isfinite(bars.to_numpy()).all()
        valid_ohlcv = (finite and (bars.low<=bars[["open","close"]].min(axis=1)).all()
            and (bars.high>=bars[["open","close"]].max(axis=1)).all() and bars.volume.ge(0).all()
            and (bars.volume%1==0).all() and (bars[["open","high","low","close"]]*4%1==0).all().all())
        valid = bars.index.equals(clock) and valid_ohlcv
        coverage[label] = dict(bars=len(bars),valid_fields=bool(valid_ohlcv),eligible=bool(valid))
        if valid:
            sessions[label] = bars
    return coverage,sessions


def streaming_check(brain, bars, batch):
    actual = {}
    for bar in bars.itertuples():
        warning = brain.update(bar.Index.to_pydatetime(),bar.open,bar.high,bar.low,bar.close,bar.volume)
        if warning is not None:
            actual[bar.Index] = warning
    assert list(actual) == list(batch.stamp)
    errors = {}
    for k in MODELS:
        x = np.array([row[k] for row in actual.values()])
        np.testing.assert_allclose(x,batch[k],atol=1e-11,rtol=1e-10)
        errors[k] = float(abs(x-batch[k]).max())
    np.testing.assert_array_equal([row["prior_n"] for row in actual.values()],batch.prior_n)
    np.testing.assert_array_equal([row["earliest"]==1 for row in actual.values()],batch.possible)
    return errors


def run(cache, destination):
    admission=audit(cache)
    if not admission["passed"]:
        raise ValueError("cross-vendor admission failed")
    data,receipt=kaggle(2023,cache)
    coverage,sessions=complete_sessions(data)
    book, daily, errors = [], {}, []
    tapes = {0: [], 1: []}
    ledgers={0:[],1:[]}
    mem,stream=Hazard(),ReservoirWarning()
    for date,bars in sessions.items():
        z=encode(bars)
        for delay in ledgers:
            fills,path,equity=simulate(bars,z,delay,"original")
            ledgers[delay].append(fills.assign(date=date))
            tapes[delay].append(bars.join(equity).assign(date=date,bar_start=bars.index).reset_index(drop=True))
            if delay==0:
                held=set(path.bar_start) if len(path) else set()
        scored=z.join(bars).assign(date=date,stamp=bars.index,held=bars.index.isin(held)).reset_index(drop=True)
        warnings=issue(scored,mem)
        assert warnings.resolved.all()
        errors.append(streaming_check(stream,bars,warnings))
        book.append(warnings)
        reachable=warnings[warnings.possible]
        daily[date]=dict(warnings=len(warnings),reachable=len(reachable),flips=int(reachable.reversal.sum()),
            prior_n=int(warnings.prior_n.iloc[0]),brier={k:float(((reachable[k]-reachable.reversal)**2).mean())
                                                      for k in MODELS} if len(reachable) else {})
    if not book:
        raise ValueError("no eligible sessions")
    rows=pd.concat(book)
    subsets={k:statistics(g,list(coverage)) for k,g in [("all",rows),("reachable",rows[rows.possible]),
              ("held_reachable",rows[rows.held&rows.possible])]}
    economics={}
    for delay,parts in ledgers.items():
        market=pd.concat(tapes[delay],ignore_index=True)
        trades=pd.concat(parts,ignore_index=True)
        ledger=normalize_trades(trades)
        costs={}
        for cost in (3,6,9):
            net=trades.gross_usd-cost
            costs[cost]=dict(net=float(net.sum()),without_three_best=float(net.sum()-net.clip(lower=0).nlargest(3).sum()),
                **drawdown_bounds(equity_events(ledger,market,cost)))
        economics[delay]=dict(trades=len(trades),gross=float(trades.gross_usd.sum()),costs=costs)
    r=subsets["reachable"]
    enough_days=sum(d["reachable"]>0 for d in daily.values())>=20
    passed=enough_days and r["n"]>=1000 and r["paired"]["feasibility"]["ci95"][1]<0
    report=dict(contract=receipt,coverage=coverage,eligible_sessions=len(sessions),primary_passed=bool(passed),
        max_abs_stream_probability_error={k:max(e[k] for e in errors) for k in MODELS},
        daily=daily,subsets=subsets,parent_economics=economics)
    destination.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args();run(a.cache,a.output)
