"""Boundary for canceling a pending order as its remaining arrival time shrinks."""
from math import sqrt


def cancel_due(side,limit,span,bar,remaining):
    if remaining<=0:
        return False
    distance=side*(bar["close"]-limit)
    adverse_half=side*(2*bar["close"]-bar["high"]-bar["low"])>0
    return adverse_half and distance>span*sqrt(remaining/12)
