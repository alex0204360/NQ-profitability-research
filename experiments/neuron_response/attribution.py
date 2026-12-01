"""Pair by issue date, signal minute and side, including unmatched trades."""
from pathlib import Path
import pandas as pd


def attribute(df):
    keys = ['panel','date','signal','side']
    a, b = [df[df.policy == k].set_index(keys)[['entry','exit','gross']] for k in ('original','neuron')]
    pairs = a.join(b, how='outer', lsuffix='_original', rsuffix='_neuron', validate='one_to_one')
    pairs['delta'] = pairs.gross_neuron.fillna(0) - pairs.gross_original.fillna(0)
    pairs['type'] = 'unchanged'
    pairs.loc[pairs.exit_original != pairs.exit_neuron, 'type'] = 'changed'
    pairs.loc[pairs.gross_original.isna(), 'type'] = 'added'
    pairs.loc[pairs.gross_neuron.isna(), 'type'] = 'skipped'
    return pairs.reset_index()


if __name__ == '__main__':
    import sys
    for name in sys.argv[1:]:
        folder = Path(name)
        pairs = attribute(pd.read_csv(folder/'trades.csv'))
        pairs.to_csv(folder/'attribution.csv',index=False)
        byday = pairs.groupby('date').delta.sum()
        print(folder, pairs.groupby(['panel','type']).delta.agg(['size','sum']),
              'excluding three best dates', byday.sum()-byday.nlargest(3).sum())
