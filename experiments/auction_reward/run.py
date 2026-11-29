"""Score all frozen, chronologically issued first-decision rewards."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .neuron import RewardCells, range_sensor

NAMES = {"pooled":"neutral","price":"x_price","joint":"x_volume"}


def inputs(root):
    ledger = pd.read_csv(root/"hold_work/results/first-decisions.csv.gz")
    assert ledger.eligible.all() and ledger.discretionary.all()
    ledger["stamp"]=pd.to_datetime(ledger.bar_start,utc=True)
    tape = pd.read_csv(root/"capacity/results/scores.csv.gz",usecols=["panel","bar_start","high","low"])
    tape["stamp"]=pd.to_datetime(tape.bar_start,utc=True)
    tape=tape.sort_values(["panel","stamp"])
    parts=tape.groupby("panel")
    contiguous=parts.stamp.diff()==pd.Timedelta(minutes=1)
    tape["upper_before"]=parts.high.shift().where(contiguous)
    tape["lower_before"]=parts.low.shift().where(contiguous)
    act = pd.read_csv(root/"hold_work/results/activations.csv.gz",usecols=[
        "trade_id","bar_start","direction","volume","prior_mean_volume","model","panel","delay","entry_time"])
    act=act[act.model.eq("original")].copy()
    act["stamp"]=pd.to_datetime(act.bar_start,utc=True)
    key=["panel","delay","trade_id"]
    act=act.merge(ledger[key+["stamp"]].rename(columns={"stamp":"decision"}),
                  on=key,validate="many_to_one")
    act=act[act.stamp<=act.decision].merge(tape.drop(columns="bar_start"),on=["panel","stamp"],validate="many_to_one")
    states=[]
    for group,path in act.groupby(key):
        price_state=volume_state=0.
        path=path.sort_values("stamp")
        assert path.stamp.iloc[0]==pd.Timestamp(path.entry_time.iloc[0])
        for b in path.itertuples():
            novelty,participation,impulse=range_sensor(b.high,b.low,b.upper_before,b.lower_before,
                                                      b.direction,b.volume,b.prior_mean_volume)
            price_state=(price_state+novelty)/2
            volume_state=(volume_state+impulse)/2
        assert b.stamp==b.decision
        states.append(dict(zip(key,group),novelty=novelty,participation=participation,x_price=price_state,
                           x_volume=volume_state,measured_bars=len(path)))
    out=ledger.merge(pd.DataFrame(states),on=key,validate="one_to_one")
    assert len(out)==len(ledger)
    np.testing.assert_array_equal(out.realized_hold_pts,out.direction*(out.original_exit_price-out.next_executable_price))
    out["source"]=np.where(out.panel.eq("external"),"external60","discovery40")
    out["neutral"]=0.
    return out


def forecast(cohort):
    cells={name:RewardCells() for name in NAMES}
    prior_n=0
    archive=[]
    for _,day in cohort.groupby("date",sort=True):
        day=day.sort_values("stamp").copy()
        day["prior_n"]=prior_n
        for name,feature in NAMES.items():
            cell=cells[name]
            edge,se,means,errors=cell.read(day[feature].to_numpy())
            day[name+"_edge"]=edge
            day[name+"_se"]=se
            day[name+"_hold_pts"]=-edge*day.entry_scale
            day[name+"_exit"]=edge>se
            day[name+"_reward_usd"]=np.where(edge>se,-2*day.realized_hold_pts,0.)
            if name=="joint":
                for index,direction in enumerate(("minus","plus")):
                    day["mass_"+direction]=cell.mass[index]
                    day["mu_"+direction]=means[index]
                    day["se_"+direction]=errors[index]
        # The alternative fill and original exit are resolved during their issue session.
        for col in ("original_exit_time","next_executable_time"):
            dates=pd.to_datetime(day[col],utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
            assert dates.eq(day.date).all()
        reward=(-day.realized_hold_pts/day.entry_scale).to_numpy()
        for name,feature in NAMES.items():
            cells[name].settle(day[feature].to_numpy(),reward)
        prior_n+=len(day)
        archive.append(day)
    return pd.concat(archive)


def statistics(rows,book):
    dates=sorted(book.date.unique())
    n=len(dates)
    starts=np.random.default_rng(604).integers(n,size=(10000,(n+4)//5,1))
    blocks=((starts+np.arange(5))%n).reshape(10000,-1)[:,:n]
    counts=rows.groupby("date").size().reindex(dates,fill_value=0).to_numpy()[blocks].sum(axis=1)

    def compare(values, by_trade):
        daily=values.groupby(rows.date).sum().reindex(dates,fill_value=0).to_numpy()
        totals=daily[blocks].sum(axis=1)
        draws=totals[counts>0]/counts[counts>0] if by_trade else totals
        return dict(value=float(values.mean() if by_trade else values.sum()),ci95=np.quantile(draws,[.025,.975]).tolist())

    result=dict(original_trades=len(book),decisions=len(rows),models={},paired={})
    for name in NAMES:
        dollars=rows[name+"_reward_usd"]
        result["models"][name]=dict(exits=int(rows[name+"_exit"].sum()),increment_usd=float(dollars.sum()),
            margin_overrides=int((rows[name+"_edge"].gt(0)&~rows[name+"_exit"]).sum()),
            mse=float(((rows[name+"_hold_pts"]-rows.realized_hold_pts)**2).mean()),
            without_three_best=float(dollars.sum()-dollars.clip(lower=0).nlargest(3).sum()),
            net={c:float((book.gross_usd-c).sum()+dollars.sum()) for c in (3,6,9)})
    result["always_exit_increment"]=float(-2*rows.realized_hold_pts.sum())
    result["paired"]["mse_vs_zero"]=compare((rows.joint_hold_pts-rows.realized_hold_pts)**2-rows.realized_hold_pts**2,True)
    for name in ("price","pooled"):
        result["paired"]["reward_vs_"+name]=compare(rows.joint_reward_usd-rows[name+"_reward_usd"],False)
    return result


def run(root,dest):
    samples=inputs(root)
    trades=pd.read_csv(root/"capacity/results/trades.csv.gz").query("model=='original'").copy()
    trades["source"]=np.where(trades.panel.eq("external"),"external60","discovery40")
    all_rows,report=[],{}
    for (source,delay),g in samples.groupby(["source","delay"]):
        rows=forecast(g)
        report.setdefault(source,{})[int(delay)]=statistics(rows,trades[trades.source.eq(source)&trades.delay.eq(delay)])
        all_rows.append(rows)
    dest.mkdir(exist_ok=True,parents=True)
    paths=["hold_work/results/first-decisions.csv.gz","hold_work/results/activations.csv.gz",
           "capacity/results/scores.csv.gz","capacity/results/trades.csv.gz"]
    report["sha256"]={p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in paths}
    pd.concat(all_rows).drop(columns="stamp").to_csv(dest/"decisions.csv.gz",index=False,compression={"method":"gzip","mtime":0})
    (dest/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("experiments",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    run(a.experiments,a.output)
