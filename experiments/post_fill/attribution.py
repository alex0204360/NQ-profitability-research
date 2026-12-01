"""Matched signed short dollars, with a fixed 18-minute post-confirmation horizon."""
import argparse
from itertools import groupby
from pathlib import Path

import pandas as pd
from experiments.escape_survival.study import Decision
from .sources import PANELS, bars


def reconstruct(tape):
    brain = Decision()
    for date, group in groupby(tape, key=lambda b: b['date']):
        session = list(group)
        for i, bar in enumerate(session):
            event = brain.step(bar)
            if not event:
                continue
            center = event['center']
            first, entry, later, exit0, exit1 = [session[i+j]['open'] for j in (-5,1,2,19,20)]
            gross = 2*(entry-exit0)
            yield dict(**event, regime='AM' if bar['minute'] < 720 else 'PM',
                       center_to_pulse_fill=2*(center-first), pulse_fill_to_six_fill=2*(first-entry),
                       post_gross=gross, net=gross-9, entry_delay_delta=2*(later-entry),
                       exit_delay_delta=2*(exit0-exit1), delayed_net=2*(later-exit1)-9)
        brain.escape.scale.finish(session)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('market', type=Path)
    p.add_argument('out', type=Path)
    a = p.parse_args()
    a.out.mkdir(exist_ok=True, parents=True)
    df = pd.concat([pd.DataFrame(reconstruct(bars(panel,a.market))).assign(panel=panel) for panel in PANELS])
    df.to_csv(a.out/'opportunity.csv',index=False)
    cols = list(df.loc[:,'center_to_pulse_fill':'delayed_net'])
    for keys,name in [(['panel','date'],'date'),(['panel','survived','regime'],'regime')]:
        df.groupby(keys)[cols].sum().to_csv(a.out/f'opportunity_{name}.csv')
    print(df.groupby('panel')[cols].sum().to_string())
