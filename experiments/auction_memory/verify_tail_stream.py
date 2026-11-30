"""Compare the tail stream CLI with the frozen MNQH3 probability ledger."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from .contract import load_contract


PROBABILITIES = ("phase", "flat", "local", "atr")


def _by_key(rows):
    records = {}
    for row in rows:
        key = (row["date"], int(row["minute"]), int(row["delay"]), int(row["cost"]))
        if key in records:
            raise ValueError(f"duplicate probability key {key}")
        records[key] = row
    return records


def verify(source, results):
    admission = json.loads((results / "admission.json").read_text())
    receipt = admission["receipt"]
    if receipt["symbol"] != "MNQH3" or source.stat().st_size != 6655947:
        raise ValueError("expected the frozen MNQH3 input")
    bars, coverage, contract_receipt = load_contract(
        source, receipt["requested_start"], receipt["requested_end"],
        receipt["symbol"], receipt["sha256"],
    )
    admitted = {
        date for date, fields in admission["coverage"].items() if fields["admission"]
    }
    bars = [bar for bar in bars if bar["date"] in admitted]
    if ({bar["date"] for bar in bars} != admitted or len(bars) != receipt["returned_bars"]
            or len(admitted) != receipt["returned_sessions"]
            or any(not coverage[date]["admission"] for date in admitted)):
        raise ValueError("loaded tape does not match the frozen admission")
    process = subprocess.run(
        [sys.executable, "-m", "experiments.auction_memory.tail_observer"],
        input="".join(json.dumps(bar) + "\n" for bar in bars), text=True,
        capture_output=True, check=True,
    )
    observed = _by_key(json.loads(line) for line in process.stdout.splitlines())
    ledger = results / "probabilities.csv.gz"
    with gzip.open(ledger, "rt", newline="") as handle:
        expected = _by_key(csv.DictReader(handle))
    matched = observed.keys() & expected.keys()
    maxima = {
        field: max(abs(observed[key][field] - float(expected[key][field])) for key in matched)
        for field in PROBABILITIES
    }
    report = {
        "source": {key: contract_receipt[key] for key in ("symbol", "sha256")},
        "admitted_sessions": len(admitted),
        "admitted_bars": len(bars),
        "ledger_sha256": hashlib.sha256(ledger.read_bytes()).hexdigest(),
        "stream_rows": len(observed),
        "ledger_rows": len(expected),
        "matched_unique_keys": len(matched),
        "missing_keys": len(expected.keys() - observed.keys()),
        "extra_keys": len(observed.keys() - expected.keys()),
        "prior_date_count_mismatches": sum(
            observed[key]["prior_dates"] != int(expected[key]["prior_dates"]) for key in matched
        ),
        "max_absolute_probability_error": maxima,
    }
    report["exact_match"] = (
        not any(report[key] for key in ("missing_keys", "extra_keys", "prior_date_count_mismatches"))
        and all(error == 0 for error in maxima.values())
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    report = verify(args.source, args.results)
    (args.results / "stream_verification.json").write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["exact_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
