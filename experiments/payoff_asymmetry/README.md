# Close location and volume failed the signed holding-value test

The circuit estimated future gains and losses separately, matching earlier trades by where the current minute closed within its range and how much volume arrived relative to its prior average. Historical labels entered only after their entire date ended. An independent direct evaluation of the product weights matched all 923 recurrent signed predictions. Both money and squared error are evaluated on already examined sessions.

| Panel and fills | Decisions | Change from original | Whole book at $6 per trip | Change after removing three largest savings |
|---|---:|---:|---:|---:|
| Discovery, next open | 218 | −$267 | +$185.50 | −$2,126 |
| Discovery, extra minute | 181 | −$387 | −$710.50 | −$1,243 |
| External, next open | 272 | +$388 | −$3,433 | −$675 |
| External, extra minute | 252 | −$94.50 | −$2,829 | −$858.50 |

The signed forecast had higher squared error than a zero-point forecast in all four comparisons. The $388 external next-open improvement disappeared with a minute of delay and depended on the largest interventions. The mechanism failed its prespecified promotion test. A transaction-level or genuinely different economic hypothesis is still needed; further tuning these same observations would supply no independent evidence.

[Registered experiment](protocol.md) · [All controls, intervals and attribution](results/summary.json) · [Per-decision outputs](results/decisions.csv.gz)

```sh
python -m experiments.payoff_asymmetry.run experiments /tmp/mnq-payoff
cmp /tmp/mnq-payoff/summary.json experiments/payoff_asymmetry/results/summary.json
cmp /tmp/mnq-payoff/decisions.csv.gz experiments/payoff_asymmetry/results/decisions.csv.gz
```
