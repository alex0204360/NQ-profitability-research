# Run the one-close reservoir warning locally

Give the circuit one completed one-minute MNQ bar per call. It returns the original parent forecast in points, the earliest possible reversal close, the learned next-close reversal probability and the three registered control probabilities. A return of `None` means the bar does not issue a warning. Use one instance per source and instrument history. The forecasting API uses NumPy, the Python standard library and the frozen weight files in this branch.

```python
from datetime import datetime
from experiments.local_warning.stream import ReservoirWarning

brain = ReservoirWarning()
for bar in completed_bars:
    warning = brain.update(datetime.fromisoformat(bar["bar_start"]),
                           bar["open"], bar["high"], bar["low"], bar["close"], bar["volume"])
    if warning is not None:
        print(warning["issue"], warning["forecast_pts"], warning["earliest"], warning["grid"])
```

Inputs must be chronologically ordered, offset-aware New York regular-session minute starts. Supply completed OHLCV bars only. A missing minute restarts the parent's 32-bar warmup. Each session's matured labels enter the grid at the next session boundary. Replaying the same ordered history rebuilds the state. The caller supplies feed identity, exchange calendar and first-receipt timing. The printed issue time is the scheduled completed-bar time. A future observer needs to record actual receipt time separately. This release runs offline and places no orders.

For an existing CSV with columns `bar_start,open,high,low,close,volume`, run the first command below. The CLI writes one JSON record per issued warning and represents infinite barrier distance by null. Reproduce the tests and full archived comparison with the other commands.

```sh
python -m experiments.local_warning.stream completed_bars.csv > warnings.jsonl
python -m unittest experiments.local_warning.test_stream experiments.certified_horizon.test_bound experiments.reversal_hazard.test_neuron
python -m experiments.local_warning.verify experiments /tmp/mnq-stream-verification.json
cmp /tmp/mnq-stream-verification.json experiments/local_warning/verification.json
```

Across 38,996 bars on 100 previously studied sessions, the streaming circuit issued all 32,753 reference warnings at the same timestamps. The parent sign, horizon and number of historical observations agreed on every issuance. The largest absolute difference in the learned probability was 1.38×10⁻¹³. For extremely small stock, the distance ratio is very large and absolute difference alone is misleading. The largest finite ratio difference scaled by one plus its reference magnitude was below 10⁻¹². These comparisons establish implementation equivalence on the archived tape. Market validation and economics have separate endpoints. [Numerical verification](verification.json) · [Warning study](../reversal_hazard/README.md) · [Horizon proof](../certified_horizon/README.md) · [Prospective registration](../reversal_hazard/prospective.md)
