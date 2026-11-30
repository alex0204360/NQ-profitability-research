"""Independently reconstruct the cells, editor choices and matched dollar rewards."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


RULES = ("parent", "always", "pooled", "price", "unguarded", "joint")


def verify(root):
    decisions=pd.read_csv(root/"auction_reward/results/decisions.csv.gz")
    editor=pd.read_csv(root/"neuron_editor/results/decisions.csv.gz")
    opening=json.loads((root/"neuron_editor/results/editor_days.json").read_text())
    keys=["source","delay","trade_id"]
    rows=decisions.merge(editor[keys+["editor_author","editor_exit","editor_reward"]],on=keys,
                         validate="one_to_one")
    assert len(rows)==len(decisions)==len(editor)
    rows["parent"]=False
    rows["always"]=True
    rows["unguarded"]=rows.joint_edge.gt(0)
    for k in ("pooled","price","joint"):
        rows[k]=rows[k+"_exit"]
    for (source,delay),panel in rows.groupby(["source","delay"]):
        for date,day in panel.groupby("date"):
            past=panel[panel.date<date]
            assert day.prior_n.eq(len(past)).all()
            for name,coordinate in [("joint","x_volume"),("price","x_price"),("pooled","neutral")]:
                prior=past[coordinate].to_numpy()
                reward=(-past.realized_hold_pts/past.entry_scale).to_numpy()
                # Evaluate every past outcome explicitly, independently of the recurrent sums.
                cell_means=[]
                cell_errors=[]
                for sign in (-1,1):
                    weights=(1+sign*prior)/2
                    mass=16+weights.sum()
                    mean=(weights*reward).sum()/mass
                    err=np.sqrt(max(0,(16+(weights*reward**2).sum())/mass-mean**2)/mass)
                    cell_means.append(mean)
                    cell_errors.append(err)
                q=day[coordinate].to_numpy()
                weights=np.column_stack([(1-q)/2,(1+q)/2])
                m,e=weights@cell_means,weights@cell_errors
                np.testing.assert_allclose(day[name+"_edge"],m,atol=1e-12)
                np.testing.assert_allclose(day[name+"_se"],e,atol=1e-12)
                np.testing.assert_array_equal(day[name+"_exit"],m>e)
    for source,dates in opening.items():
        panel=rows[rows.source.eq(source)].copy()
        for date,record in dates.items():
            past=panel[panel.date<date]
            scores={}
            for rule in RULES:
                gains=(-2*past.realized_hold_pts).where(past[rule],0.)
                values=[]
                for delay in (0,1):
                    s=gains[past.delay==delay].groupby(past.date).sum()
                    values.append(s.sum()-max(0.,s.max()) if len(s) else 0.)
                scores[rule]=min(values)
            np.testing.assert_allclose([scores[k] for k in RULES],[record["scores"][k] for k in RULES])
            chosen=max(RULES,key=scores.get)
            assert chosen==record["selected"]
            day=panel[panel.date.eq(date)]
            assert day.editor_author.eq(chosen).all()
            np.testing.assert_array_equal(day.editor_exit,day[chosen])
            np.testing.assert_array_equal(day.editor_reward,(-2*day.realized_hold_pts).where(day[chosen],0))
    return dict(matched_decisions=len(rows),verified_daily_editors=sum(map(len,opening.values())),
                volume_price_and_pooled_readouts="matched",candidate_and_editor_actions="matched")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("experiments",type=Path);p.add_argument("out",type=Path)
    args=p.parse_args()
    args.out.write_text(json.dumps(verify(args.experiments),indent=2)+"\n")
