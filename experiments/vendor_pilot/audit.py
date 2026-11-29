"""Check pinned vendor files and the preregistered full-session eligibility criterion."""
import argparse
import hashlib
import io
import json
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import pandas as pd

SAMPLES = {"MNQ2022Z":(67601,"2787d7df93221021764a27ee92bd4115"),
           "MNQ2023Z":(64935,"3eb2164e2f2ffec695adb3e69786fe83")}
ROOT = "https://portaradownloadersampledata.s3.amazonaws.com/1%20Minute/MNQ/"


def fetch(contract):
    size,md5 = SAMPLES[contract]
    with urlopen(ROOT+contract+".txt",timeout=30) as response:
        raw = response.read()
        assert response.headers["ETag"].strip('"') == md5
    assert len(raw) == size and hashlib.md5(raw).hexdigest() == md5
    return raw


def audit(contract):
    raw = fetch(contract)
    cols = ["symbol","date","time","open","high","low","close","count","volume"]
    df = pd.read_csv(io.BytesIO(raw),header=None,names=cols,dtype={"time":str,"date":str})
    assert df.symbol.eq(contract).all()
    ts = pd.to_datetime(df.date+df.time.str.zfill(4),format="%Y%m%d%H%M").dt.tz_localize("America/Chicago")
    assert ts.is_monotonic_increasing and ts.is_unique
    valid = (df.low <= df[["open","close"]].min(axis=1)) & (df.high >= df[["open","close"]].max(axis=1))
    assert valid.all() and (df.volume.ge(0)&df["count"].ge(0)).all()
    assert np.all(df[["open","high","low","close"]].to_numpy()*4%1==0)
    coverage = {}
    for day,g in ts.groupby(ts.dt.date):
        begin=pd.Timestamp(day,tz="America/Chicago")+pd.Timedelta(hours=8,minutes=30)
        full=pd.date_range(begin,periods=390,freq="min")
        present=full.intersection(pd.DatetimeIndex(g))
        coverage[str(day)] = {"total_file_minutes":len(g),"cash_session_minutes":len(present),
            "first_cash_stamp":present[0].isoformat() if len(present) else None,
            "last_cash_stamp":present[-1].isoformat() if len(present) else None,"complete":len(present)==390}
    assert not any(z["complete"] for z in coverage.values()), "A complete session requires primary scoring"
    return dict(url=ROOT+contract+".txt",bytes=len(raw),md5=SAMPLES[contract][1],
                sha256=hashlib.sha256(raw).hexdigest(),rows=len(df),coverage=coverage)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    dest=parser.parse_args().output
    report={"contracts":{name:audit(name) for name in SAMPLES},"eligible_sessions":0,"issued_forecasts":0}
    dest.write_text(json.dumps(report,indent=2)+"\n")
