"""Read finalized regular-session OHLCV JSON lines on stdin; emit next-open targets."""
import json
import sys
from .decision import Decision


def main():
    brain = Decision()
    for line in sys.stdin:
        bar = json.loads(line)
        side = brain.step(bar)
        print(json.dumps(dict(date=bar['date'], completed_minute=bar['minute'],
                              next_open_target_mnq=side)), flush=True)


if __name__ == '__main__':
    main()
