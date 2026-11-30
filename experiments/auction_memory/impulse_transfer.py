"""Causal streaming evaluator for the frozen impulse-context networks.

The matrix files are authoritative. A compact closed-form expression derived
from those fixed matrices is checked against their forward pass on every step.
This module evaluates features and forecasts only; it contains no trade logic.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np


_MATRIX_DIR = Path(__file__).resolve().parents[1] / "impulse_context"
_VERSIONS = ("v06", "v08", "v09")


def _models() -> dict[str, dict[str, Any]]:
    result = {}
    for version in _VERSIONS:
        path = _MATRIX_DIR / f"{version}.json"
        result[version] = json.loads(path.read_text(encoding="utf-8"))
        if result[version].get("input_dim") != 18 or result[version].get("activation") != "relu":
            raise ValueError(f"unexpected frozen matrix format: {path}")
    return result


def _matrix_forward(model: dict[str, Any], x: np.ndarray) -> float:
    activation = x.astype(np.float64, copy=True)
    for layer in model["layers"]:
        w = np.asarray(layer["W"], dtype=np.float64)
        b = np.asarray(layer["b"], dtype=np.float64)
        activation = np.maximum(activation @ w.T + b, 0.0)
    output = model["output"]
    w = np.asarray(output["W"], dtype=np.float64)
    b = np.asarray(output["b"], dtype=np.float64)
    return float((activation @ w.T + b).reshape(-1)[0])


def _literal_scores(x: np.ndarray) -> tuple[dict[str, float], dict[str, float]]:
    """Closed-form readouts independently reduced from the frozen matrices."""
    if x.shape != (18,):
        raise ValueError("impulse input must contain exactly 18 normalized values")
    background = float(x[:14].sum() / 7.0)
    recent = x[13::-1]
    cumulative = np.cumsum(recent)
    overhead = float(np.maximum(0.0, -cumulative).mean())
    soft_roughness = float(np.abs(cumulative).mean())
    upper = float(x[16])
    upper_pair = x[14:16]
    impulse = float(upper_pair.sum())
    cap = float(2.0 * max(0.0, float(upper_pair.min())))
    base = impulse - background - abs(background) - upper - 2.0
    normalized = {
        "v06": float(min(np.clip(base, 0.0, 1.0), cap)),
        "v08": float(min(np.clip(base - overhead, 0.0, 1.0), cap)),
        "v09": float(min(np.clip(base - 0.5 * soft_roughness, 0.0, 1.0), cap)),
    }
    diagnostics = {"impulse": impulse, "overhead": overhead, "upper": upper}
    return normalized, diagnostics


def _date_minute(bar: dict[str, Any]) -> tuple[str, int]:
    if "timestamp" in bar:
        value = bar["timestamp"]
        if isinstance(value, datetime):
            stamp = value
        else:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        day = stamp.date().isoformat()
        minute = stamp.hour * 60 + stamp.minute
        if "date" in bar and str(bar["date"]) != day:
            raise ValueError("bar date disagrees with its timestamp")
        if "minute" in bar and int(bar["minute"]) != minute:
            raise ValueError("bar minute disagrees with its timestamp")
        return day, minute
    if "date" not in bar or "minute" not in bar:
        raise ValueError("bar requires timestamp or both date and minute")
    day = date.fromisoformat(str(bar["date"])).isoformat()
    minute = int(bar["minute"])
    if not 0 <= minute < 1440:
        raise ValueError("minute must be an ET minute of day in [0, 1439]")
    return day, minute


class ImpulseTransfer:
    """Stream one observed session at a time through v06, v08 and v09.

    `step(bar)` accepts a dict with OHLC plus either (date, minute) in ET or a
    timestamp. It returns None until 16 consecutive close differences exist;
    thereafter it returns normalized diagnostics and version forecasts in
    points. A date change or any non-consecutive minute resets the history.
    """

    def __init__(self) -> None:
        self._models = _models()
        self.reset()

    def reset(self) -> None:
        self._bars: list[dict[str, float]] = []
        self._date: str | None = None
        self._last_minute: int | None = None
        self._position = -1

    def step(self, bar: dict[str, Any]) -> dict[str, Any] | None:
        day, minute = _date_minute(bar)
        if self._date is not None:
            if day != self._date:
                self.reset()
            elif self._last_minute is None or minute <= self._last_minute:
                raise ValueError("duplicate or backward minute")
            elif minute != self._last_minute + 1:
                self.reset()
        required = ("open", "high", "low", "close")
        if any(k not in bar for k in required):
            raise ValueError("bar requires open, high, low and close")
        op, high, low, close = (float(bar[k]) for k in required)
        if not np.isfinite([op, high, low, close]).all() or high < max(op, close, low) or low > min(op, close, high):
            raise ValueError("invalid OHLC bar")
        self._date = day
        self._last_minute = minute
        self._position += 1
        self._bars.append({"open": op, "high": high, "low": low, "close": close})
        if self._position < 16:
            return None

        bars = self._bars
        i = self._position
        # replay.py's close differences at position i use closes i-16 through i.
        close_window = np.asarray([b["close"] for b in bars[i - 16:i + 1]], dtype=np.float64)
        returns = np.diff(close_window)
        # rolling(14).mean().shift(2) at i is the mean of ranges i-15 through i-2.
        scale_ranges = np.asarray([b["high"] - b["low"] for b in bars[i - 15:i - 1]], dtype=np.float64)
        if scale_ranges.size != 14:
            raise AssertionError("scale window must contain exactly 14 completed bars")
        scale = float(scale_ranges.mean())
        divisor = scale if scale > 0.0 else 1.0
        current = bars[i]
        x = np.concatenate((
            returns,
            np.asarray([current["high"] - current["close"], current["close"] - current["low"]]),
        )) / divisor
        if x.shape != (18,):
            raise AssertionError("frozen impulse feature vector must have dimension 18")

        normalized, diagnostics = _literal_scores(x)
        matrix_normalized = {version: _matrix_forward(self._models[version], x) for version in _VERSIONS}
        for version in _VERSIONS:
            if abs(matrix_normalized[version] - normalized[version]) > 1e-12:
                raise AssertionError(f"{version} frozen matrix and reduced algebra disagree")
        return {
            "date": day,
            "minute": minute,
            "position": i,
            "scale": scale,
            "impulse": diagnostics["impulse"],
            "overhead": diagnostics["overhead"],
            "upper": diagnostics["upper"],
            "v06": normalized["v06"] * scale,
            "v08": normalized["v08"] * scale,
            "v09": normalized["v09"] * scale,
        }
