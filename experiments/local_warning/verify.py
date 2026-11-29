"""Replay only OHLCV through the public API and compare with frozen research outputs."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .stream import ReservoirWarning


def verify(root):
    score_path = root/"capacity/results/scores.csv.gz"
    warning_path = root/"reversal_hazard/results/warnings.csv.gz"
    horizon_path = root/"certified_horizon/results/horizons.csv.gz"
    tape = pd.read_csv(score_path, usecols=["bar_start","panel","open","high","low","close","volume"])
    tape["source"] = np.where(tape.panel.eq("external"),"external60","discovery40")
    tape["stamp"] = pd.to_datetime(tape.bar_start,utc=True)
    warnings = pd.read_csv(warning_path)
    warnings["stamp"] = pd.to_datetime(warnings.stamp,utc=True)
    horizon = pd.read_csv(horizon_path,usecols=["source","stamp","earliest"])
    horizon["stamp"] = pd.to_datetime(horizon.stamp,utc=True)
    reference = warnings.merge(horizon,on=["source","stamp"],validate="one_to_one")
    report = {"input_sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [score_path,warning_path,horizon_path]}}
    for source, panel in tape.groupby("source"):
        local = ReservoirWarning()
        book = []
        for row in panel.sort_values("stamp").itertuples():
            result = local.update(row.stamp.to_pydatetime(),row.open,row.high,row.low,row.close,row.volume)
            if result is not None:
                book.append(result)
        actual = pd.DataFrame(book)
        actual.index = pd.DatetimeIndex(pd.to_datetime(actual.bar_start,utc=True),name="stamp")
        expected = reference[reference.source.eq(source)].set_index("stamp").sort_index()
        assert actual.index.equals(expected.index)
        np.testing.assert_array_equal(actual.prior_n,expected.prior_n)
        np.testing.assert_array_equal(actual.earliest,expected.earliest)
        np.testing.assert_array_equal(actual.forecast_pts.gt(0),expected.reservoir.gt(0))
        errors = {}
        for name in ("forecast_pts","stock","ratio","constant","feasibility","laplace","grid"):
            left = actual[name].to_numpy()
            right = expected["reservoir" if name=="forecast_pts" else name].to_numpy()
            np.testing.assert_array_equal(np.isinf(left),np.isinf(right))
            finite=np.isfinite(right)
            diff = np.abs(left[finite]-right[finite])
            tol = 1e-11 if name != "ratio" else 1e-8
            np.testing.assert_allclose(left[finite],right[finite],atol=tol,rtol=1e-9)
            errors[name] = dict(max_abs=float(diff.max()),max_scaled=float((diff/(1+abs(right[finite]))).max()))
        report[source] = dict(input_bars=len(panel),issued=len(book),issuance_mismatches=0,
                              horizon_mismatches=0,forecast_sign_mismatches=0,prior_count_mismatches=0,errors=errors)
    return report


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiments",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(verify(args.experiments),indent=2,allow_nan=False)+"\n")
