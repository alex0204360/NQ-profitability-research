"""Download only the seven exposed files listed in the committed receipt."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    dest = parser.parse_args().destination
    dest.mkdir(parents=True, exist_ok=True)
    for name, receipt in json.loads(Path(__file__).with_name('downloads.json').read_text()).items():
        path = dest / name
        if not path.exists():
            temp = path.with_suffix('.part')
            subprocess.run(['curl', '-fsSL', '--retry', '2', '--range', f"0-{receipt['bytes']-1}",
                            receipt['url'], '-o', str(temp)], check=True)
            if hashlib.sha256(temp.read_bytes()).hexdigest() != receipt['sha256']:
                raise ValueError(f'Download hash mismatch for {name}')
            temp.replace(path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != receipt['sha256']:
            raise ValueError(f'Existing file hash mismatch for {name}')
