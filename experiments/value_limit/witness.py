"""Two synthetic price laws with identical reversal information and opposite hold value."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.capacity.neuron import encode
from experiments.capacity.run import simulate


def make_bars(move):
    clock = pd.date_range("2026-01-20 09:30",periods=390,freq="min",tz="America/New_York")
    previous=20000.
    rows=[]
    for t in clock:
        minute=t.strftime("%H:%M")
        end=previous+(2. if minute=="15:48" else move if minute=="15:54" else 0.)
        width=24 if minute=="15:54" else 4
        rows.append((previous,previous+width,previous-width,end,128 if minute>="15:47" else 1))
        previous=end
    bars=pd.DataFrame(rows,index=clock,columns=["open","high","low","close","volume"])
    assert (bars.close.between(bars.low,bars.high)).all() and (bars*4%1==0).all().all()
    return bars


def replay(move):
    bars=make_bars(move)
    z=encode(bars)
    t=bars.index[-7]  # 15:53 bar start
    assert t.strftime("%H:%M")=="15:53"
    u=t+pd.Timedelta(minutes=1)
    assert z.at[u,"scale"]==8 and bars.at[u,"close"]-bars.at[u,"open"]==move
    trades,path,_=simulate(bars,z,0,"original")
    row=path[path.bar_start.eq(t)].iloc[0]
    assert row.direction==1 and row.discretionary
    assert row.original_exit_time.strftime("%H:%M")=="15:55" and row.next_executable_time==u
    assert z.at[t,"reservoir"]>0 and z.at[t,"reservoir"]/z.at[t,"scale"]<=z.at[t,"stock"]
    return dict(move_pts=move,minutes_to_parent_exit=(row.original_exit_time-row.next_executable_time).total_seconds()/60,original_exit_reason=str(trades.iloc[-1].reason),
        original_side=str(row.side),start_forecast=float(z.at[t,"reservoir"]),
        start_stock=float(z.at[t,"stock"]),signed_hold_pts=float(row.original_exit_price-row.next_executable_price),
        next_forecast=float(z.at[u,"reservoir"]),next_stock=float(z.at[u,"stock"]),
        next_charge=float(z.at[u,"charge"]),flip=bool(z.at[u,"reservoir"]<=0))


def witness():
    cases={}
    for name,moves in {"A":(8,-24),"B":(24,-8)}.items():
        rows=[replay(m) for m in moves]
        grid=np.arange(17)/16
        # Equal-weight distribution of adverse moves seen by every threshold cell.
        tails=(np.array([-m/8 for m in moves])[:,None]>=grid).mean(axis=0)
        mean_hold=float(np.mean([r["signed_hold_pts"] for r in rows]))
        cases[name]=dict(paths=rows,adverse_tail=tails.tolist(),p_flip=float(np.mean([r["flip"] for r in rows])),
                         expected_signed_hold_pts=mean_hold,expected_increment_usd=2*mean_hold)
    for a,b in zip(cases["A"]["paths"],cases["B"]["paths"]):
        for key in ("start_forecast","start_stock","next_forecast","next_stock","next_charge","flip"):
            assert a[key]==b[key]
        assert a["original_exit_reason"]==b["original_exit_reason"]=="time"
        assert a["minutes_to_parent_exit"]==b["minutes_to_parent_exit"]==1
    assert cases["A"]["adverse_tail"]==cases["B"]["adverse_tail"]==[.5]*17
    assert [x["expected_signed_hold_pts"] for x in cases.values()]==[-8.,8.]
    return cases


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("output",type=Path)
    a=p.parse_args();a.output.write_text(json.dumps(witness(),indent=2)+"\n")
