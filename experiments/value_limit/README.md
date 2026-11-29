# A perfectly calibrated reversal warning can coexist with opposite holding values

Start at the same completed 15:53 bar with the original reservoir already long. Sell at the 15:54 open or keep the position until the original 15:55 exit. In each constructed market the next move has two equally likely outcomes. Both markets share the observed prefix, the 15:54 open, volume, high and low, and the two direction draws. Each path is tick-valid.

| Synthetic market | Gain branch | Loss branch | True probability of reversal | Expected signed holding value | Increment for one MNQ |
|---|---:|---:|---:|---:|---:|
| A | +8 points | −24 points | 50% | −8 points | −$16 |
| B | +24 points | −8 points | 50% | +8 points | +$16 |

The encoder's scale is eight points. Each draw saturates the parent's signed routing and generates zero new charge. Coupled positive draws produce the same next parent forecast in both markets, as do coupled negative draws. Each of the 17 adverse-move threshold cells through one scale unit has exactly the same population probability in both markets. The common entry, same number of round trips and original cutoff make the signed values executable under the tested open-fill model. Equal friction cancels in the hold-versus-exit comparison.

The true residual duration is also exactly one minute on all four paths. Even supplying a perfect duration oracle leaves the two laws indistinguishable on these predictors. The sign of expected holding value therefore cannot be recovered from even the entire exact reversal-tail vector alone. A profitable economic readout must distinguish the sizes of future executable gains and losses, or use additional information that constrains them. This proof explains how the historical reversal warning could replicate while trading tests lost money. These are constructed market laws; their 50% probability and dollar increments are mathematical witnesses.

The executable witness generates four full synthetic sessions and passes each through the checked-in parent encoder and reference simulator. [Frozen construction](protocol.md) · [Actual replay states and values](results.json)

```sh
python -m experiments.value_limit.witness /tmp/mnq-value-limit.json
cmp /tmp/mnq-value-limit.json experiments/value_limit/results.json
```
