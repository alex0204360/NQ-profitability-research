"""Reproduce the preregistered MNQH4 range-only historical test."""
import argparse
import json
from pathlib import Path

from .contract import load_contract
from .score_adaptive import range_run


URL = ("https://www.kaggle.com/api/v1/datasets/download/brandenmorris/"
       "mnq-1m-q4-2022-q4-2025-ts-ohlcv-sym/mnq-1m%2Fmnq-q1-2024.csv?datasetVersionNumber=1")
HOLIDAYS = {"2024-01-15","2024-02-19"}


def run(source,digest,out):
    if source.stat().st_size != 6983297:
        raise ValueError("Kaggle file size differs from published version metadata")
    bars,coverage,receipt=load_contract(source,"2024-01-02","2024-02-29","MNQH4",digest)
    for d in HOLIDAYS:
        coverage[d].update(admission=False,quality="excluded_cash_holiday")
    bars=[b for b in bars if b["date"] not in HOLIDAYS]
    receipt.update(path=source.name,url=URL,returned_bars=len(bars),
                   returned_sessions=sum(d["admission"] for d in coverage.values()))
    out.mkdir(parents=True,exist_ok=True)
    (out/"admission.json").write_text(json.dumps(dict(receipt=receipt,coverage=coverage),indent=2)+"\n")
    if receipt["returned_sessions"] < 30:
        raise ValueError("insufficient sessions for five warmup dates and 25 scoring dates")
    summary=range_run(bars,out)[0]
    passed=summary["dates"] >= 25 and all(summary["delta"][k]["ci"][1]<0 for k in ("clock","local"))
    (out/"verdict.json").write_text(json.dumps(dict(primary_passed=passed,endpoint="range only"),indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("sha256")
    p.add_argument("out",type=Path)
    args=p.parse_args()
    run(args.source,args.sha256,args.out)
