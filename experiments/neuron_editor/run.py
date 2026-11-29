"""Authorize a single existing decision rule before each new session begins."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.auction_reward.risk import KEY, OHLC, read_decisions, replace_exits, risk, tag_source

RULES=("parent","always","pooled","price","unguarded","joint")
EDITORS=("editor","raw","worst_delay")


def choose(total,best):
    return {"editor":(total-best).min(axis=0),
            "raw":total.mean(axis=0),
            "worst_delay":total.min(axis=0)}


def route(sample,dates):
    sample=sample.copy()
    sample["parent"]=False
    sample["always"]=True
    sample["unguarded"]=sample.joint_edge.gt(0)
    for name in ("pooled","price","joint"):
        sample[name]=sample[name+"_exit"]
    actions=sample[list(RULES)]
    hypothetical=actions.mul(-2*sample.realized_hold_pts,axis=0)
    sums=hypothetical.groupby([sample.date,sample.delay]).sum()
    history={}
    total=np.zeros((2,len(RULES)))
    best=np.zeros_like(total)
    for i,date in enumerate(dates):
        score=choose(total,best)
        selected={name:RULES[int(np.argmax(values))] for name,values in score.items()}
        history[date]={"selected":selected["editor"],"scores":dict(zip(RULES,score["editor"])),
                       "prior_days":i,"choices":selected,
                       "raw_scores":dict(zip(RULES,score["raw"])),
                       "worst_delay_scores":dict(zip(RULES,score["worst_delay"]))}
        day=sums.reindex([(date,0),(date,1)],fill_value=0).to_numpy()
        total+=day
        best=np.maximum(day,best)
    for name in EDITORS:
        selection=sample.date.map({d:z["choices"][name] for d,z in history.items()})
        action=actions.to_numpy()[np.arange(len(sample)),selection.map(RULES.index).to_numpy()]
        sample[name+"_author"]=selection
        sample[name+"_exit"]=action
        sample[name+"_reward"]=np.where(action,-2*sample.realized_hold_pts,0.)
    return history,sample


def interval(series,dates):
    n=len(dates)
    starts=np.random.default_rng(604).integers(n,size=(10000,(n+4)//5,1))
    blocks=((starts+np.arange(5))%n).reshape(10000,-1)[:,:n]
    values=series.reindex(dates,fill_value=0).to_numpy()
    return dict(usd=float(values.sum()),ci95=np.quantile(values[blocks].sum(axis=1),[.025,.975]).tolist())


def run(root,out):
    dfile=root/"auction_reward/results/decisions.csv.gz"
    tfile=root/"capacity/results/trades.csv.gz"
    sfile=root/"capacity/results/scores.csv.gz"
    trades=tag_source(pd.read_csv(tfile).query("model=='original'").copy())
    for k in ("entry_time","exit_time"):
        trades[k]=pd.to_datetime(trades[k],utc=True)
    trades=trades.set_index(KEY,verify_integrity=True)
    eligible,ready=read_decisions(dfile,trades)
    assert ready.all()
    tape=tag_source(pd.read_csv(sfile,usecols=["panel","bar_start","date",*OHLC]))
    tape["bar_start"]=pd.to_datetime(tape.bar_start,utc=True)
    reports,days,book={},{},[]
    for source,group in eligible.reset_index().groupby("source"):
        market=tape[tape.source.eq(source)]
        dates=sorted(market.date.unique())
        market=market.set_index("bar_start",verify_integrity=True).sort_index()
        days[source],routed=route(group,dates)
        book.append(routed)
        for delay,sample in routed.groupby("delay"):
            cell={}
            base=trades[trades.index.get_level_values("source").isin([source]) & (trades.index.get_level_values("delay")==delay)]
            for name in EDITORS:
                edits=sample[sample[name+"_exit"]].set_index(KEY)
                ledger=replace_exits(base,edits)
                reward=sample[name+"_reward"]
                record=dict(exits=len(edits),increment_usd=float(reward.sum()),
                    without_best_three=float(reward.sum()-reward.clip(lower=0).nlargest(3).sum()),
                    interval_vs_parent=interval(reward.groupby(sample.date).sum(),dates),
                    interval_vs_joint=interval((reward-sample.joint_reward_usd).groupby(sample.date).sum(),dates),
                    costs={})
                for c in [3,6,9]:
                    net=float((ledger.gross_usd-c).sum())
                    assert np.isclose(net-(base.gross_usd-c).sum(),reward.sum())
                    record["costs"][c]=dict(net=net,**risk(ledger,market,c))
                cell[name]=record
            reports.setdefault(source,{})[int(delay)]=cell
    out.mkdir(exist_ok=True,parents=True)
    reports["input_sha256"]={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [dfile,tfile,sfile]}
    (out/"summary.json").write_text(json.dumps(reports,indent=2,allow_nan=False)+"\n")
    (out/"editor_days.json").write_text(json.dumps(days,indent=2,allow_nan=False)+"\n")
    cols=["source","date","delay","trade_id","bar_start","realized_hold_pts"]
    cols+=[name+suffix for name in EDITORS for suffix in ("_author","_exit","_reward")]
    pd.concat(book)[cols].to_csv(out/"decisions.csv.gz",index=False,compression={"method":"gzip","mtime":0})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("experiments",type=Path);p.add_argument("out",type=Path)
    args=p.parse_args();run(args.experiments,args.out)
