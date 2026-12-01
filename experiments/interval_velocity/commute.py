"""Causal paired crossing-time and crossing-volume neurons."""
import argparse
from dataclasses import dataclass, field
import json
from math import floor
from pathlib import Path
import pandas as pd
from experiments.auction_memory.engine import simulate


@dataclass
class Edge:
    low: float
    high: float
    side: int = 0
    last_time: int = 0
    volume_at_contact: float = 0.
    trips: dict = field(default_factory=dict)
    last_direction: int = 0
    used: set = field(default_factory=set)

    def update(self, minute, close, cumulative):
        side = -1 if close <= self.low else 1 if close >= self.high else 0
        if side:
            if self.side and side != self.side:
                dt = minute-self.last_time
                self.trips[side] = (minute,dt,cumulative-self.volume_at_contact) if dt > 1 else None
                self.last_direction = side
                self.used.clear()
            self.side, self.last_time, self.volume_at_contact = side, minute, cumulative
            return None
        if abs(close - (self.high+self.low)/2) > (self.high-self.low)/4:
            return None
        up, down = self.trips.get(1), self.trips.get(-1)
        if not up or not down or minute-min(up[0],down[0]) > 96:
            return None
        if min(up[2],down[2]) <= 0:
            return None
        time_side = int(2*up[1] <= down[1]) - int(2*down[1] <= up[1])
        vol_side = int(2*up[2] <= down[2]) - int(2*down[2] <= up[2])
        both = time_side if time_side == vol_side else 0
        pulses = []
        for name,side in [('both',both),('time',time_side)]:
            pulse = side if name not in self.used else 0
            if pulse:
                self.used.add(name)
            pulses.append(pulse)
        return (self.low,up[1],down[1],up[2],down[2],self.last_direction,*pulses)


def detect(day):
    width = 18.
    anchor = float(day.open.iloc[0])
    events = []
    edges = {}
    cumulative = 0.
    previous = None
    for bar in day.itertuples(index=False):
        tick = floor((bar.close-anchor)/width)
        # On first adding an exterior lane, all earlier closes were outside
        # on the same side. The last previous close suffices to seed contact.
        for key in (tick-1,tick,tick+1):
            if key not in edges:
                edge = Edge(anchor+key*width,anchor+(key+1)*width)
                if previous is not None:
                    edge.update(previous.minute,previous.close,cumulative)
                edges[key] = edge
        cumulative += bar.volume
        for edge in edges.values():
            event = edge.update(bar.minute,bar.close,cumulative)
            if event is not None:
                events.append((bar.date,bar.minute,*event))
        previous = bar
    return events


def score(frame,directory,dense=False):
    rows = [e for _,day in frame.groupby('date',sort=False) for e in detect(day)]
    events = pd.DataFrame(rows,columns=['date','minute','lane','up_time','down_time','up_volume',
                                        'down_volume','last_side','both','time'])
    if dense:
        # Use the time-only pulse's original consumption of the one-use latch.
        t = events.time
        keep = ((t.gt(0) & events.up_volume.mul(2).gt(events.down_volume)) |
                (t.lt(0) & events.down_volume.mul(2).gt(events.up_volume)))
        events['dense'] = t.where(keep,0)
        events['complement'] = t.where(~keep,0)
    directory.mkdir(parents=True,exist_ok=True)
    events.to_csv(directory/'activations.csv.gz',index=False)
    g = frame[['date','minute']].merge(events,how='left',on=['date','minute'],validate='one_to_one')
    name_main = 'dense' if dense else 'both'
    main = g[name_main].fillna(0).astype(int)
    live = main.ne(0)
    metrics = {'paired_central_observations':len(events),'pulses':int(live.sum()),
               'disagree_last':int((live & main.ne(g.last_side)).sum()),'runs':{}}
    signals = {name_main:main,'time':g.time.fillna(0).astype(int),'last':g.last_side.where(live,0),
               'long':live.astype(int),'short':-live.astype(int),'inverted':-main}
    if dense:
        signals['complement'] = g.complement.fillna(0).astype(int)
    trades,days=[],[]
    bars = frame.to_dict('records')
    for name, signal in signals.items():
        for delay in (0,1):
            for cost in (3,6,9):
                book = simulate(bars,signal.tolist(),delay,cost)
                daily = pd.DataFrame(book['daily'])
                metrics['runs'][f'{name}_d{delay}_c{cost}'] = {
                    **book['summary'],'active_dates':int(daily.n.gt(0).sum()),
                    'net_less_top3_dates':daily.pnl.sum()-daily.pnl.nlargest(3).sum()}
                if cost == 9:
                    trades.append(pd.DataFrame(book['trades']).assign(rule=name,delay=delay))
                    days.append(daily.assign(rule=name,delay=delay))
    pd.concat(trades,ignore_index=True).to_csv(directory/'trades_9.csv.gz',index=False)
    pd.concat(days,ignore_index=True).to_csv(directory/'days_9.csv.gz',index=False)
    (directory/'summary.json').write_text(json.dumps(metrics,indent=2)+'\n')
    print({k:v for k,v in metrics.items() if k!='runs'})
    for name in signals:
        print(name, [metrics['runs'][f'{name}_d{d}_c9'] for d in (0,1)])


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('source',type=Path)
    p.add_argument('directory',type=Path)
    p.add_argument('--dense',action='store_true')
    args=p.parse_args()
    score(pd.read_csv(args.source),args.directory,args.dense)
