# Even perfect daily rule selection could not pay stressed costs on the external panel

The six rules decide whether to exit at the first eligible close of each fixed original position. Give a hypothetical editor advance knowledge of the entire sample and let it change rules before each session. On the 60 exposed external sessions, the greatest achievable minimum net over both fill delays was **−$18 at $9 per trip**, even with unlimited daily switching. The best possible next-open book itself reached only −$18. A common schedule attaining that bound made +$412.50 at the extra-minute fill. This is an exact ceiling for these rules, original positions, costs and one-author-per-day clock.

| Hindsight switch budget | Discovery best worse-delay net at $9 | External best worse-delay net at $9 |
|---|---:|---:|
| Zero | −$855 | −$4,908.50 |
| One | +$221 | −$3,144.50 |
| Two | +$1,160.50 | −$2,778 |
| Three | +$1,251 | −$2,182 |
| Unlimited | +$3,078.50 to +$3,090.50 | −$18 |

Discovery needed only one perfectly timed switch to produce a positive net at both delays. External results show why an editor trained to imitate a winning schedule on discovery would still face a structural limit. A different economic action, input, or decision clock could change the feasible set. The bound grants advance knowledge, ignores drawdown constraints and covers only this frozen book. Reduced friction would change the ceiling.

For each switch budget, dynamic programming maximizes weighted daily net under several weights on the two fill schedules. The lesser net of any feasible schedule is at most each weighted optimum. Each proposed schedule also supplies a constructive lower bound. Matching upper and lower bounds certify the optimum. A separate exhaustive enumeration verifies the algorithm on a small panel. [Frozen protocol](protocol.md) · [All bounds and hindsight witnesses](results.json)

```sh
python -m unittest experiments.switch_budget.test_bound
python -m experiments.switch_budget.run experiments /tmp/mnq-switch-envelope.json
cmp /tmp/mnq-switch-envelope.json experiments/switch_budget/results.json
```
