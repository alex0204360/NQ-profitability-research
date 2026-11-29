"""Frozen one-decision gain/loss memories, trained only on prior dates."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

MODELS = {"pooled":["one"], "price":["one","x"], "volume_only":["one","v"],
          "joint":["one","x","v","xv"]}


def predict(rows):
    rows = rows.sort_values("bar_start").copy()
    width = rows.high - rows.low
    rows["one"] = 1.
    rows["x"] = (rows.direction*(2*rows.close-rows.high-rows.low)/width.where(width>0)).fillna(0)
    total = rows.volume+rows.prior_mean_volume
    rows["v"] = ((rows.volume-rows.prior_mean_volume)/total.where(total>0)).fillna(0)
    rows["xv"] = rows.x*rows.v
    assert (rows[["x","v"]].abs()<=1).all().all()
    output=[]
    memories={name:np.zeros((len(cols),3)) for name,cols in MODELS.items()}
    for _,day in rows.groupby("date",sort=True):
        day=day.copy()
        day["zero"]=0.
        normalized=day.realized_hold_pts/day.entry_scale
        targets=np.column_stack([np.ones(len(day)),normalized.clip(lower=0),(-normalized).clip(lower=0)])
        for name,cols in MODELS.items():
            features=day[cols].to_numpy()
            weights,up,down=(features@memories[name]).T
            assert (weights>=-1e-10).all()
            gain=day.entry_scale*up/(16+weights)
            loss=day.entry_scale*down/(16+weights)
            day[name]=gain-loss
            if name=="joint":
                day["gain_pts"],day["loss_pts"]=gain,loss
            memories[name]+=features.T@targets
        output.append(day)
    return pd.concat(output)


def evaluate(rows,book):
    assert rows.trade_id.is_unique and book.trade_id.is_unique
    assert rows.trade_id.isin(book.trade_id).all()
    gross=book.set_index("trade_id").gross_usd.loc[rows.trade_id].to_numpy()
    dates=sorted(book.date.unique())
    n=len(dates)
    starts=np.random.default_rng(604).integers(n,size=(10000,(n+4)//5,1))
    blocks=((starts+np.arange(5))%n).reshape(10000,-1)[:,:n]
    counts=rows.groupby("date").size().reindex(dates,fill_value=0).to_numpy()[blocks].sum(axis=1)
    r=dict(decisions=len(rows),original_trades=len(book),models={},paired_mse={})
    y=rows.realized_hold_pts
    for name in ["zero",*MODELS]:
        early=rows[name]<0
        delta=(-2*y).where(early,0)
        r["models"][name]=dict(mse=float(((rows[name]-y)**2).mean()),early=int(early.sum()),
            increment_usd=float(delta.sum()),without_three_best=float(delta.sum()-delta.clip(lower=0).nlargest(3).sum()),
            costs={c:dict(net=float((book.gross_usd-c).sum()+delta.sum()),
                saved_on_losers=float(delta[gross<c].clip(lower=0).sum()),
                added_loss_on_losers=float(-delta[gross<c].clip(upper=0).sum()),
                surrendered_on_winners=float(-delta[gross>c].clip(upper=0).sum()),
                added_gain_on_winners=float(delta[gross>c].clip(lower=0).sum())) for c in [3,6,9]})
    for ctrl in ["zero","price"]:
        diff=(rows.joint-y)**2-(rows[ctrl]-y)**2
        daily=diff.groupby(rows.date).sum().reindex(dates,fill_value=0).to_numpy()
        nonempty=counts>0
        r["paired_mse"][ctrl]=dict(mean=float(diff.mean()),
            ci95=np.quantile(daily[blocks].sum(axis=1)[nonempty]/counts[nonempty],[.025,.975]).tolist())
    return r


def run(root,dest):
    decision_file=root/"hold_work/results/first-decisions.csv.gz"
    trade_file=root/"hold_work/results/trades.csv.gz"
    d=pd.read_csv(decision_file)
    t=pd.read_csv(trade_file).query("model == 'original'").copy()
    d["bar_start"]=pd.to_datetime(d.bar_start,utc=True)
    assert (d.eligible & d.discretionary).all() and d.realized_hold_pts.notna().all()
    assert np.allclose(d.realized_hold_pts,d.direction*(d.original_exit_price-d.next_executable_price))
    for z in [d,t]:
        z["source"]=np.where(z.panel.eq("external"),"external60","discovery40")
    reports,archive={},[]
    for (s,delay),sample in d.groupby(["source","delay"]):
        pred=predict(sample)
        reports.setdefault(s,{})[int(delay)]=evaluate(pred,t[t.source.eq(s)&t.delay.eq(delay)])
        archive.append(pred[["date","bar_start","source","delay","trade_id","x","v","gain_pts","loss_pts",
                             "zero",*MODELS,"realized_hold_pts"]])
    reports["sha256"]={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [decision_file,trade_file]}
    dest.mkdir(parents=True,exist_ok=True)
    pd.concat(archive).to_csv(dest/"decisions.csv.gz",index=False,compression={"method":"gzip","mtime":0})
    (dest/"summary.json").write_text(json.dumps(reports,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiments",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    run(args.experiments,args.output)
