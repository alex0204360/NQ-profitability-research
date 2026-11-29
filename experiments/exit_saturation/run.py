"""Learn the signed value of waiting one more open after a parent exit signal."""
import argparse
import hashlib
import json
from pathlib import Path
from datetime import time

import numpy as np
import pandas as pd

MINUTE = pd.Timedelta(minutes=1)
NY = "America/New_York"
FEATURES = {"pooled": ["bias"], "clipped": ["bias", "c"], "tail": ["bias", "c", "z"]}


def read_inputs(root):
    tape = pd.read_csv(root/"capacity/results/scores.csv.gz",usecols=[
        "bar_start","date","panel","scale","charge","signed_release","stock","open","close"])
    tape["stamp"] = pd.to_datetime(tape.bar_start,utc=True)
    trades = pd.read_csv(root/"capacity/results/trades.csv.gz")
    trades = trades[trades.model.eq("original")].copy()
    trades["source"] = np.where(trades.panel.eq("external"),"external60","discovery40")
    for key in ("entry_time","exit_time","exit_signal_time"):
        trades[key] = pd.to_datetime(trades[key],utc=True)
    trades = trades.sort_values("entry_time")
    trades["next_entry"] = trades.groupby(["source","delay"]).entry_time.shift(-1)
    return tape,trades


def decisions(tape,trades):
    days = {key:day.set_index("stamp").sort_index() for key,day in tape.groupby(["panel","date"])}
    result = []
    for tr in trades[trades.reason.eq("signal")].itertuples():
        day, signal = days[tr.panel,tr.date],tr.exit_signal_time
        due = signal+(2+tr.delay)*MINUTE
        if due.tz_convert(NY).time()>time(15,55) or signal-MINUTE not in day.index:
            continue
        assert tr.exit_time == due-MINUTE and day.at[tr.exit_time,"open"] == tr.exit
        idx = day.index.searchsorted(due)
        if idx == len(day):
            raise ValueError("no observed open to flatten extended exposure")
        extended = day.index[idx]
        assert pd.isna(tr.next_entry) or extended <= tr.next_entry
        side = 1 if tr.side=="long" else -1
        scale = day.at[signal,"scale"]
        raw = -side*(day.at[signal,"close"]-day.at[signal-MINUTE,"close"])/scale
        t = max(0.,raw)
        c, excess = min(1.,t),max(0.,t-1)
        if t >= 1:
            assert abs(day.at[signal,"charge"]) < 1e-11
            assert abs(side*day.at[signal,"signed_release"]+day.at[signal-MINUTE,"stock"]) < 1e-11
        extended_price = day.at[extended,"open"]
        result.append(dict(source=tr.source,panel=tr.panel,delay=tr.delay,date=tr.date,trade_id=tr.trade_id,
            signal_start=signal,issue=signal+MINUTE,side=tr.side,scale=scale,original_time=tr.exit_time,
            original_price=tr.exit,extended_time=extended,extended_price=extended_price,gap=extended!=due,
            t=t,c=c,z=excess/(1+excess),bias=1.,y=side*(extended_price-tr.exit)))
    return pd.DataFrame(result)


def forecast(group):
    samples = []
    moments = {k:np.zeros(len(cols)) for k,cols in FEATURES.items()}
    grams = {k:16*np.eye(len(cols)) for k,cols in FEATURES.items()}
    for _,day in group.groupby("date",sort=True):
        day = day.copy()
        day["zero"] = 0.
        for name,cols in FEATURES.items():
            x = day[cols].to_numpy()
            weights = np.linalg.solve(grams[name],moments[name])
            day[name] = day.scale*(x@weights)
            day[name+"_last_weight"] = weights[-1]
            grams[name] += x.T@x
            moments[name] += x.T@(day.y/day.scale).to_numpy()
        samples.append(day)
    return pd.concat(samples)


def summarize(rows, baseline):
    dates = sorted(baseline.date.unique())
    n = len(dates)
    starts = np.random.default_rng(604).integers(n,size=(10000,(n+4)//5,1))
    blocks = ((starts+np.arange(5))%n).reshape(10000,-1)[:,:n]

    def aggregate(values):
        daily = values.groupby(rows.date).sum().reindex(dates,fill_value=0).to_numpy()
        return daily[blocks].sum(axis=1)

    def interval(numerator, denominator=1):
        return np.quantile(numerator/denominator,[.025,.975]).tolist()

    report = dict(original_trades=len(baseline),signal_exits=int(baseline.reason.eq("signal").sum()),
        scheduled=len(rows),saturated=int(rows.t.ge(1).sum()),gap_fills=int(rows.gap.sum()),
        changed_vs_clipped=int((rows["tail"].gt(0)!=rows.clipped.gt(0)).sum()),models={},paired={})
    for name in ("zero","pooled","clipped","tail","always"):
        acted = rows[name].gt(0) if name!="always" else pd.Series(True,index=rows.index)
        delta = 2*rows.y.where(acted,0)
        report["models"][name] = dict(extensions=int(acted.sum()),increment_usd=delta.sum(),
            net={k:float((baseline.gross_usd-k).sum()+delta.sum()) for k in (3,6,9)})
        if name!="always":
            e = (rows[name]-rows.y)**2
            report["models"][name].update(mse=e.mean(),mse_saturated=e[rows.t.ge(1)].mean())
    for name in ("zero","clipped"):
        diff = (rows["tail"]-rows.y)**2-(rows[name]-rows.y)**2
        den = aggregate(pd.Series(1,index=rows.index))
        report["paired"]["mse_minus_"+name] = dict(delta=diff.mean(),ci95=interval(aggregate(diff),den))
    delta = 2*rows.y*(rows["tail"].gt(0).astype(int)-rows.clipped.gt(0).astype(int))
    report["paired"]["increment_minus_clipped_usd"] = dict(delta=delta.sum(),ci95=interval(aggregate(delta)))
    return report


def run(root,out):
    tape,trades = read_inputs(root)
    samples = decisions(tape,trades)
    book,report = [],{}
    for (source,delay),group in samples.groupby(["source","delay"]):
        issued = forecast(group)
        book.append(issued)
        baseline = trades[trades.source.eq(source) & trades.delay.eq(delay)]
        report.setdefault(source,{})[int(delay)] = summarize(issued,baseline)
    report["sha256"] = {f:hashlib.sha256((root/"capacity/results"/f).read_bytes()).hexdigest()
                        for f in ("scores.csv.gz","trades.csv.gz")}
    out.mkdir(exist_ok=True,parents=True)
    pd.concat(book).to_csv(out/"decisions.csv.gz",index=False,compression={"method":"gzip","mtime":0})
    (out/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiments",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    run(args.experiments,args.output)
