# Can an editor choose which exit rule earns authority?

At each session open the editor chose an exit rule using only earlier sessions. Its score was the smaller of the rewards under the two fill schedules after deleting the best day at each schedule. Each reward is the dollars saved or surrendered by leaving an original position early. Following the original earns zero incremental dollars. All policies pay the same round-trip friction for the same original trades.

| Exposed panel | Fill | Edited exits | Improved / damaged / flat | Dollars gained / lost | Increment vs original | Book net at $6 | Upper intrabar drawdown at $6 |
|---|---|---:|---:|---:|---:|---:|---:|
| Discovery | Next open | 43 | 21 / 21 / 1 | $1,074 / $1,922 | −$848 | −$395.50 | $3,496 |
| Discovery | Extra minute | 34 | 14 / 20 / 0 | $927 / $1,727 | −$800 | −$1,123.50 | $3,928.50 |
| External | Next open | 174 | 99 / 75 / 0 | $6,209 / $6,227 | −$18 | −$3,839 | $5,367.50 |
| External | Extra minute | 156 | 79 / 77 / 0 | $5,368.50 / $5,408.50 | −$40 | −$2,774.50 | $4,619 |

The external next-open editor was right on 56.9% of its changes. Its average saving was $62.72 and its average mistake cost $83.03. The lower frequency of mistakes did not pay for their larger size. The interval for total external next-open incremental reward was [−$2,683, +$2,593]. No cell cleared the admission conditions. Discovery favored the original on 32 opens, the unguarded joint rule on six and unconditional early exit on two. External favored unconditional early exit on 39 opens, the original on 20 and the unguarded rule once. The conservative joint cell never won a daily selection. A simpler policy can earn authority under the rules, even when the proposed new neuron does not.

The ledger attributes returns to the fixed original trades. Counterfactual shadow rewards are feasible in this replay because entry schedules are fixed. An unrestricted strategy with new entries is a different experiment. Preserve these components as diagnostics for future experiments.

[Protocol](protocol.md) · [All risk and reward comparisons](results/summary.json) · [Daily choices and shadow scores](results/editor_days.json) · [Every eligible decision](results/decisions.csv.gz) · [Visual replay and offline download](https://github.com/alex0204360/NQ-profitability-research/tree/research/auction-range-reward/experiments/auction_reward)

```sh
python -m experiments.neuron_editor.run experiments /tmp/mnq-editor
cmp /tmp/mnq-editor/summary.json experiments/neuron_editor/results/summary.json
cmp /tmp/mnq-editor/editor_days.json experiments/neuron_editor/results/editor_days.json
cmp /tmp/mnq-editor/decisions.csv.gz experiments/neuron_editor/results/decisions.csv.gz
```
