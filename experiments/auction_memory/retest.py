"""A delayed short that requires an observed rebound and a close back below it."""


def choose(day,signal,center,rule):
    if rule=="original":
        return signal
    price=day[signal]["close"]
    if center<=price:
        return None
    midpoint=(price+center)/2
    for i in range(signal+1,signal+5):
        b=day[i]
        if b["close"]>=center:
            return None
        if rule=="retest" and b["high"]>=midpoint and b["close"]<midpoint:
            return i
    return signal+4 if rule=="defer" else None
