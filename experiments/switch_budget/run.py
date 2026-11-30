"""Bound the two-latency portfolio attainable by an editor with hindsight."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.neuron_editor.run import RULES


def day_books(root, source):
    trades = pd.read_csv(root/"capacity/results/trades.csv.gz").query("model == 'original'").copy()
    source_mask = trades.panel.eq("external") == (source=="external60")
    original = trades[source_mask].copy()
    original["net"] = original.gross_usd-9
    dates = sorted(original.date.unique())
    decisions = pd.read_csv(root/"auction_reward/results/decisions.csv.gz")
    decisions = decisions[decisions.source.eq(source)].copy()
    decisions["parent"] = False
    decisions["always"] = True
    decisions["unguarded"] = decisions.joint_edge.gt(0)
    for name in ("pooled","price","joint"):
        decisions[name] = decisions[name+"_exit"]
    grid = pd.MultiIndex.from_product([dates,(0,1)],names=["date","delay"])
    base = original.groupby(["date","delay"]).net.sum().reindex(grid,fill_value=0.)
    dollar_delta = decisions[list(RULES)].mul(-2*decisions.realized_hold_pts,axis=0)
    daily = dollar_delta.groupby([decisions.date,decisions.delay]).sum().reindex(grid,fill_value=0.)
    books = daily.add(base,axis=0).to_numpy().reshape(len(dates),2,len(RULES))
    np.testing.assert_array_equal(2*books,np.round(2*books))
    return dates, np.round(2*books).astype(np.int64)


def optimal_paths(values):
    """For each budget return a best weighted path, preferring fewer changes at equal value."""
    days, authors = values.shape
    negative = -(10**15)
    scores = np.full((days,authors),negative,dtype=np.int64)
    scores[0] = values[0]
    previous = np.zeros((days,days,authors),dtype=np.int16)
    for date in range(1,days):
        updated = np.full_like(scores,negative)
        updated[0] = scores[0]+values[date]
        previous[date,0]=np.arange(authors)
        for k in range(1,date+1):
            for rule in range(authors):
                choices = scores[k-1].copy()
                choices[rule] = scores[k,rule]
                prior = int(choices.argmax())
                previous[date,k,rule]=prior
                updated[k,rule]=choices[prior]+values[date,rule]
        scores=updated
    results=[]
    for budget in range(days):
        k,rule = np.unravel_index(scores[:budget+1].argmax(),scores[:budget+1].shape)
        value = int(scores[k,rule])
        path=[int(rule)]
        for date in range(days-1,0,-1):
            prev = int(previous[date,k,rule])
            k -= int(prev!=rule)
            rule=prev
            path.append(rule)
        path=path[::-1]
        assert values[np.arange(days),path].sum()==value and np.count_nonzero(np.diff(path))<=budget
        results.append((value,path))
    assert results[0][0]==values.sum(axis=0).max()
    assert results[-1][0]==values.max(axis=1).sum()
    return results


def bounds(dates, books):
    results=[dict(switch_budget=k,upper=None,achieved=None) for k in range(len(dates))]
    for w in range(11):
        weighted=w*books[:,0,:]+(10-w)*books[:,1,:]
        for result,(score,path) in zip(results,optimal_paths(weighted),strict=True):
            net=books[np.arange(len(dates)),:,path].sum(axis=0)/2
            achieved=float(net.min())
            if result["achieved"] is None or achieved>result["achieved"]:
                result.update(achieved=achieved,net_by_delay=net.tolist(),
                              witness=[RULES[x] for x in path])
            upper=score/20
            if result["upper"] is None or upper<result["upper"]:
                result.update(upper=upper,upper_weight=w/10)
    # At zero switches we have enumerated all six fixed authors so both bounds are exact.
    fixed=books.sum(axis=0).min(axis=0)/2
    best=int(fixed.argmax())
    results[0].update(upper=float(fixed[best]),achieved=float(fixed[best]),upper_weight=None,
                      net_by_delay=(books.sum(axis=0)[:,best]/2).tolist(),witness=[RULES[best]]*len(dates))
    # Every smaller-budget path remains feasible for a larger budget.
    for small,big in zip(results,results[1:]):
        if small["achieved"]>big["achieved"]:
            for key in ("achieved","net_by_delay","witness"):
                big[key]=small[key]
        assert small["upper"]<=big["upper"] and big["achieved"]<=big["upper"]
    return dict(dates=dates,fixed_rule_worse_delay=dict(zip(RULES,fixed.tolist())),
        first_possibly_positive=next((r["switch_budget"] for r in results if r["upper"]>0),None),
        first_witness_positive=next((r["switch_budget"] for r in results if r["achieved"]>0),None),
        budgets=results)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("experiments",type=Path); p.add_argument("output",type=Path)
    a=p.parse_args()
    report={s:bounds(*day_books(a.experiments,s)) for s in ("discovery40","external60")}
    a.output.write_text(json.dumps(report,indent=2)+"\n")
