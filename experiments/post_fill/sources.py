"""Restrict replay to the exposed cohorts in the parent repository."""
import json
from pathlib import Path
from experiments.auction_memory.contract import load_contract
from experiments.auction_memory.panels import load

ROOT = Path(__file__).resolve().parents[1]
PANELS = ('development', 'transfer', 'z3', 'z4', 'mnqm4', 'mnqh3', 'mnqh4')


def bars(panel, market):
    if panel in ('development', 'transfer'):
        return load('external' if panel == 'development' else 'discovery', market)
    if panel in ('z3', 'z4'):
        receipt = json.loads((ROOT / f'auction_memory/results/downside-{panel}/source.json').read_text())
        dates = receipt['included_dates']
    else:
        base = 'escape_survival' if panel == 'mnqm4' else 'auction_memory/results'
        archive = json.loads((ROOT / base / panel / 'admission.json').read_text())
        receipt = archive['receipt']
        dates = [d for d, info in archive['coverage'].items() if info['admission']]
    tape, _, _ = load_contract(market / (panel + '.csv'), min(dates), max(dates),
                                receipt['symbol'], receipt['sha256'])
    result = [b for b in tape if b['date'] in dates]
    assert len(result) == len(dates) * 390
    return result
