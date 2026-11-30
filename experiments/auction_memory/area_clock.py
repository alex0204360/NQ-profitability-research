from collections import deque

from .circulation import area,sign


class AreaClock:
    def __init__(self):
        self.window=deque(maxlen=24)
        self.last=None
        self.previous=0
        self.fired=set()
        self.half=None

    def step(self,b):
        m=b["minute"]
        if self.last!=(b["date"],m-1):
            self.window.clear()
            self.fired.clear()
            self.half=None
            self.previous=0
        self.last=b["date"],m
        self.window.append(b)
        half=0 if 600<=m<720 else 1 if 780<=m<936 else None
        if half!=self.half:
            self.fired.clear()
            self.previous=0
            self.half=half
        if half is None or len(self.window)<24:
            return None
        price=[r["close"]-r["open"] for r in self.window]
        volume=[r["volume"] for r in self.window]
        a,big=area(price[-12:],volume[-12:]),area(price,volume)
        side=sign(big) if min(abs(a),abs(big))>=0.125 and sign(a)==sign(big) else 0
        immediate=persistent=0
        if side and "immediate" not in self.fired:
            immediate=side
            self.fired.add("immediate")
        if side and self.previous==side and "persistent" not in self.fired:
            persistent=side
            self.fired.add("persistent")
        self.previous=side
        rotated=sign(area(price,volume[12:]+volume[:12])) if persistent else 0
        recent=sign(b["close"]-self.window[-3]["open"]) if persistent else 0
        return dict(short=a,long=big,side=side,immediate=immediate,persistent=persistent,
                    rotated=rotated,recent=recent)
