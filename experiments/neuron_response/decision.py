"""One MNQ. step returns desired position at the FOLLOWING minute open."""
from experiments.auction_memory.escape import Escape


def response(window):
    before, recent = window[-24:-12], window[-12:]
    volume = sum(b['volume'] for b in recent)
    prior = sum(b['volume'] for b in before)
    pressure = sum(b['volume'] * (2*b['close']-b['high']-b['low'])
                   / max(.25, b['high']-b['low']) for b in recent)
    travel = sum(b['high']-b['low'] for b in recent)
    move = recent[-1]['close'] - recent[0]['open']
    return dict(relative_volume=volume/max(1,prior), pressure=pressure/max(1,volume),
                efficiency=move/max(.25,travel))


class Decision:
    def __init__(self, companion='extend'):
        self.escape = Escape()
        self.companion = companion
        self.midday_used = False
        self.session = []
        self.side = 0
        self.deadline = 0
        self.origin = ''

    def step(self, b):
        m = b['minute']
        if m != 570 + len(self.session) or (self.session and self.session[0]['date'] != b['date']):
            raise ValueError('Supply complete, ordered RTH sessions starting at 09:30 ET')
        self.session.append(b)
        trace = self.escape.step(b)
        if self.side:
            if m == self.deadline - 23:
                self.fill = b['open']
            reclaimed = self.origin != 'absorption' and b['close'] >= self.center
            due = m >= self.deadline
            if due and self.companion == 'extend' and m < min(954, self.deadline + 24):
                recent = self.session[-12:]
                volume = sum(x['volume'] for x in recent)
                fair = sum(x['volume']*(x['high']+x['low']+x['close'])/3 for x in recent)/max(1, volume)
                due = b['close'] >= min(self.fill, fair)
            if reclaimed or due:
                self.side = 0
        elif trace and trace['pulse'] == -1:
            self.side, self.origin = -1, 'escape'
            self.center, self.deadline = trace['center'], m + 24
        elif self.companion == 'absorption' and self.escape.scale.days >= 5 and m == 749:
            r = response(self.session)
            if r['relative_volume'] > 1 and r['pressure'] * r['efficiency'] < 0:
                self.side = 1 if r['efficiency'] > 0 else -1
                self.origin, self.deadline = 'absorption', m + 24
        elif self.companion == 'failed_rally' and self.escape.scale.days >= 5 and 725 <= m <= 765 and not self.midday_used:
            block = self.session[-13:-1]
            r = response(self.session[-25:-1])
            volume = sum(x['volume'] for x in block)
            if (r['pressure'] > 0 and r['efficiency'] > 0 and b['volume'] > volume/12
                    and b['close'] < min(x['low'] for x in block)):
                self.midday_used = True
                self.side, self.origin, self.deadline = -1, 'failed_rally', m + 24
                self.center = sum(x['volume']*(x['high']+x['low']+x['close'])/3
                                  for x in block)/max(1, volume)
        if m == 959:
            self.midday_used = False
            self.escape.scale.finish(self.session)
            self.session = []
        return self.side
