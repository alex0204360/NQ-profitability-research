"""Build the offline standard-library observer and paper-replay kit."""
from pathlib import Path
from zipfile import ZIP_DEFLATED,ZipFile,ZipInfo

ROOT=Path(__file__).resolve().parents[2]
FOLDER=Path("experiments/auction_memory")
FILES=(
    "adaptive.py","engine.py","neuron.py","paper.py","range_observer.py",
    "return_memory.py","tail.py","tail_observer.py","weights.json",
    "test_engine.py","test_neurons.py","test_paper.py","test_tail.py",
    "results/transfer/range_state.json","results/transfer/tail_state.json.gz",
)
GUIDE="""MNQ local research observers
============================

From the extracted directory run with Python 3.10 or later:

    python -m unittest discover -s experiments/auction_memory -v
    python -m experiments.auction_memory.range_observer bars.jsonl
    python -m experiments.auction_memory.tail_observer bars.jsonl
    python -m experiments.auction_memory.paper bars.jsonl --delay 1 --cost 9

Feed one finalized minute per line in Eastern Time, 570 (09:30) through 959 (15:59)
in chronological order. Example of the input schema:

    {"date":"2026-11-30","minute":570,"open":20000,"high":20001,"low":19999,"close":20000.5,"volume":100}

Both observers are offline and broker-independent. The first estimates the next
12-minute high-to-low dollar span; the second estimates the chance of a $75 adverse
liquidation mark with $3, $6 or $9 round-trip friction for an equally likely side.
Both report next-open and one-extra-minute arrival. The paper command demonstrates
the retired fixed-direction rule with modeled fills.

To start cold, provide at least five complete earlier sessions to the range observer
or ten to the tail observer. For dates after Nov 25, 2026, the supplied learned
states can replace that warmup. Add the appropriate switches to the commands above:

    --load-state experiments/auction_memory/results/transfer/range_state.json --save-state next-range.json
    --load-state experiments/auction_memory/results/transfer/tail_state.json.gz --save-state next-tail.json.gz

The published checkpoint dates and feed define the research context. A local file
or stdin can supply input. Research methods, execution limits, full evidence and
source receipts are on GitHub:

https://github.com/alex0204360/NQ-profitability-research/tree/research/auction-memory-20261130/experiments/auction_memory
"""


def write(archive,name,data):
    item=ZipInfo(str(name),(2026,11,30,0,0,0))
    item.compress_type=ZIP_DEFLATED
    item.external_attr=0o644<<16
    archive.writestr(item,data)


def build():
    with ZipFile(ROOT/FOLDER/"local-observers.zip","w") as archive:
        write(archive,"READ-ME.txt",GUIDE.encode())
        for name in sorted(FILES):
            path=FOLDER/name
            write(archive,path,(ROOT/path).read_bytes())


if __name__=="__main__":
    build()
