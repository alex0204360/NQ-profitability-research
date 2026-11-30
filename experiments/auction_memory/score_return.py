"""Evaluate the frozen return-to-center revision."""
import argparse
from pathlib import Path

from .neuron import AuctionMemory
from .panels import load
from .return_memory import ReturnMemory
from .run import score


def run(panel, market, out):
    bars = load(panel, market)
    net, control = ReturnMemory(), AuctionMemory(volume=False)
    names = ["retain","solvent","body_fade","clock_retain","matched_long","matched_short"]
    pulses = {name:[] for name in names}
    activations = []
    for b in bars:
        t = net.step(b)
        clock = control.step(b)
        for name, signal in zip(names, (t["retain"],t["solvent"],t["body_fade"],
                                        -clock["reject"],abs(t["retain"]),-abs(t["retain"]))):
            pulses[name].append(signal)
        if t["side"]:
            activations.append(dict(date=b["date"], minute=b["minute"],
                                    **{k:v for k,v in t.items() if k != "anchor"}))
    score(bars,pulses,out,activations)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(a.panel,a.market,a.out)
