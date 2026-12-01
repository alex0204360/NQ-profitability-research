"""Export one of the four previously exposed normalized panels used here."""
import argparse
import csv
from hashlib import sha256
from pathlib import Path
from experiments.auction_memory import panels, premarket

DIGESTS = {
    'external':'9962ac6d825945e8410745901ddbc1c4f91f38d4a3e47f484e5d4c4fb234ca08',
    'discovery':'1e9cd999a0f34de726ad44cdc91b20849dd7bed03966acbebe2d662353fb4889',
    'z3':'54afa699a2a6aea3607cf5a06ecb9e7c4552c9c1e62fc4d18e85c73bd1c71f04',
    'z4':'aebcde9164fd75ee42b60dd08ff9029eef3c8a7583ed9715ecba7dbf40669b47',
}


def prepare(name, market_dir):
    if name in ('external','discovery'):
        rows = panels.load(name,market_dir)
    else:
        sessions, _ = premarket.load(name,market_dir)
        rows = [{'date':s['date'],**bar} for s in sessions for bar in s['rth']]
    from io import StringIO
    buffer = StringIO()
    writer = csv.DictWriter(buffer,fieldnames=['date','minute','open','high','low','close','volume'],
                            lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    blob = buffer.getvalue().encode()
    digest = sha256(blob).hexdigest()
    if digest != DIGESTS[name]:
        raise ValueError(f'{name} normalized hash mismatch: {digest}')
    market_dir.mkdir(parents=True,exist_ok=True)
    (market_dir/f'{name}-rth.csv').write_bytes(blob)


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('panel',choices=sorted(DIGESTS))
    p.add_argument('market_dir',type=Path)
    args=p.parse_args()
    prepare(args.panel,args.market_dir)
