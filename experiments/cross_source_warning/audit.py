"""Admission on external contract data, restricted to dates separate from evaluation."""
import argparse
import hashlib
import io
import json
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

from experiments.vendor_pilot.audit import fetch as fetch_portara

REGISTRY = {
    2022: (3080162, "7202a6fa1e5ae51f07295b31ab822680", "17f2b64bcf90ac22dbee62158be02e82f278a7998afed388c338e3304d6f8cc8"),
    2023: (6951785, "543e97077b62c2303efd5bc29bf5b5ee", "a5d7bc9c2dcbb055a62d4ba968d0486d43a44bfa050f796f6575c7945b239469"),
}
FIELDS = ["open","high","low","close","volume"]


def kaggle(year, cache):
    size,etag,sha=REGISTRY[year]
    path = cache/f"q4-{year}.csv"
    url = ("https://www.kaggle.com/api/v1/datasets/download/brandenmorris/"
           f"mnq-1m-q4-2022-q4-2025-ts-ohlcv-sym/mnq-1m%2Fmnq-q4-{year}.csv?datasetVersionNumber=1")
    if not path.exists():
        cache.mkdir(parents=True,exist_ok=True)
        with urlopen(Request(url, headers={"Range":f"bytes=0-{size-1}"}),timeout=60) as response:
            raw=response.read()
            assert response.headers["ETag"].strip('"')==etag
            assert len(raw)==size and hashlib.sha256(raw).hexdigest()==sha
        path.write_bytes(raw)
    raw=path.read_bytes()
    assert len(raw)==size and hashlib.md5(raw).hexdigest()==etag and hashlib.sha256(raw).hexdigest()==sha
    frame=pd.read_csv(io.BytesIO(raw))
    symbol="MNQZ"+str(year)[-1]
    frame=frame[frame.symbol.eq(symbol)].copy()
    # The archived field includes an explicit numeric UTC offset on every timestamp.
    assert frame.timestamp.str.endswith("+00:00").all()
    frame.index=pd.to_datetime(frame.timestamp,utc=True)
    assert frame.index.is_unique and frame.index.is_monotonic_increasing
    assert frame.index.second.max()==0 and frame.index.microsecond.max()==0
    assert frame.instrument_id.nunique()==1 and frame.rtype.eq(33).all() and frame.publisher_id.eq(1).all()
    receipt=dict(url=url,etag=etag,sha256=sha,bytes=size,symbol=symbol,
                 instrument_id=int(frame.instrument_id.iloc[0]),source_rows=len(frame),rtype=33,publisher_id=1)
    return frame[FIELDS],receipt


def portara(year):
    contract=f"MNQ{year}Z"
    raw=fetch_portara(contract)
    cols=["contract","date","hhmm","open","high","low","close","ticks","volume"]
    f=pd.read_csv(io.BytesIO(raw),header=None,names=cols,dtype={"date":str,"hhmm":str})
    assert f.contract.eq(contract).all()
    ts=pd.to_datetime(f.date+f.hhmm.str.zfill(4),format="%Y%m%d%H%M").dt.tz_localize("America/Chicago")
    f.index=pd.DatetimeIndex(ts).tz_convert("UTC")
    assert f.index.is_unique
    return f[FIELDS],hashlib.sha256(raw).hexdigest()


def measurements(pairs):
    if pairs.empty:
        return {"n":0}
    close=(pairs.close_vendor-pairs.close_archive).abs()
    vol=(pairs.volume_vendor-pairs.volume_archive).abs()
    per_field={col:float(pairs[col+"_vendor"].eq(pairs[col+"_archive"]).mean()) for col in FIELDS}
    return dict(n=len(pairs),median_close_error_pts=float(close.median()),within_one_point=float(close.le(1).mean()),
        volume_within_tolerance=float(vol.le(np.maximum(5,.05*pairs.volume_vendor)).mean()),
        field_exact=per_field,all_ohlcv_exact=int((pairs[[k+"_vendor" for k in FIELDS]].to_numpy()
                                                  ==pairs[[k+"_archive" for k in FIELDS]].to_numpy()).all(axis=1).sum()))


def matches(z):
    return (z["n"]>0 and z["median_close_error_pts"]<=.25 and z["within_one_point"]>=.95
            and z["volume_within_tolerance"]>=.90)


def audit(cache):
    out, totals, ok = {}, {k:[] for k in (-1,0,1)}, True
    for year in REGISTRY:
        source,receipt=kaggle(year,cache)
        vendor,receipt["portara_sha256"]=portara(year)
        vendor=vendor.tz_convert("America/New_York")
        gregorian=vendor.between_time("09:30","15:59")
        shifts={}
        for lag in (-1,0,1):
            alternative=source.copy()
            alternative.index=alternative.index+pd.Timedelta(minutes=lag)
            paired=gregorian.join(alternative,how="inner",lsuffix="_vendor",rsuffix="_archive")
            totals[lag].append(paired)
            shifts[str(lag)]=measurements(paired)
        matched=shifts["0"]
        if matched["n"]>=30:
            ok=ok and matches(matched)
        out[str(year)]=dict(receipt=receipt,rth_vendor_minutes=len(gregorian),shift=shifts,
            all_clock_concordance=measurements(vendor.join(source,how="inner",lsuffix="_vendor",rsuffix="_archive")))
    pooled={str(k):measurements(pd.concat(frames)) for k,frames in totals.items()}
    z=pooled["0"]
    ok=ok and z["n"]>=200 and matches(z) and all(
        z["median_close_error_pts"]<pooled[k]["median_close_error_pts"] for k in ("-1","1"))
    return dict(contracts=out,pooled_rth=pooled,passed=bool(ok))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    a.output.write_text(json.dumps(audit(a.cache),indent=2)+"\n")
