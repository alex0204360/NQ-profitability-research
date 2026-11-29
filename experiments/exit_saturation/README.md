# What the original exit discarded

Beyond one adverse range unit, the parent routes the same stock and admits zero new charge regardless of further price movement. The test asked whether that discarded price magnitude could guide an executable choice at the **original exit**. Each policy could hold the original position for exactly one further open. Nothing in the score accessed prices after issuance.

| Exposed panel and fills | Decisions | Saturated | Actions changed vs clipped | Change vs immediate exit | Full book net at $6 |
|---|---:|---:|---:|---:|---:|
| Discovery, next open | 355 | 71 | 1 | +$204.50 | +$657 |
| Discovery, extra minute | 326 | 68 | 2 | −$91.50 | −$415 |
| External, next open | 492 | 92 | 1 | +$329.50 | −$3,491.50 |
| External, extra minute | 463 | 74 | 11 | −$520.50 | −$3,255 |

Adding the discarded magnitude increased signed one-minute forecast MSE in all four cells. At next-open fills its paired MSE difference versus the clipped model was +0.313 [0.051, 0.642] on discovery and +0.280 [0.006, 0.615] externally. The tail only changed 15 of 1,636 decisions relative to the clipped input. On the external next-open book, always waiting one extra minute saved $373.50. The tail model saved $329.50 and the clipped control saved $330. Delaying either fill schedule by another minute reversed these improvements in the external panel.

All 305 saturated cases matched the expected frozen routing and zero charge. Every extended price existed on schedule; no extension overlapped the next original entry. No challenger met the prespecified economic and risk conditions. [Protocol](protocol.md) · [Forecasts and paired intervals](results/summary.json) · [Marked risk and attribution](results/risk.json) · [Decision ledger](results/decisions.csv.gz)

```sh
python -m experiments.exit_saturation.run experiments /tmp/mnq-saturation
cmp /tmp/mnq-saturation/decisions.csv.gz experiments/exit_saturation/results/decisions.csv.gz
cmp /tmp/mnq-saturation/summary.json experiments/exit_saturation/results/summary.json
python -m experiments.exit_saturation.risk experiments /tmp/mnq-saturation/risk.json
cmp /tmp/mnq-saturation/risk.json experiments/exit_saturation/results/risk.json
```
