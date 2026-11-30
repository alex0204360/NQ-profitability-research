# Inspect a holding decision

[Download the offline decision replay](https://github.com/alex0204360/NQ-profitability-research/raw/refs/heads/research/auction-range-reward/experiments/auction_reward/results/decision-replay.zip). Unzip it and open `decision-replay.html` in a current browser. All data are embedded. The replay covers 100 historical MNQ sessions, 1,805 original positions across two fill schedules and 923 eligible discretionary decisions. The other 882 positions followed their original exits.

![Decision circuit and original price and forecast traces](results/explorer-preview.png)

Select a trade, then select a layer to see the actual values that produced its recommendation. The price panel includes the original signed-direction forecast in points. The holding forecast is signed to the open position. Expand **Prior-session policy scores** to see which rule the editor authorized before the session. The challenger and editor can take different actions.

In **Try the decision**, choose hold or exit before revealing the later prices. A hold earns zero against the original holding policy. For an early exit, the score is the one-contract dollar saving or loss relative to that same trade. Gains and losses both count at their full magnitude. Practice allows one scored choice per date in the current visit. Viewing the outcome for a date makes that date ineligible for practice. A new visit starts a fresh practice score. The exercise uses exposed historical data.

For a concrete disagreement, choose **External 60**, **2026-03-05**, **Delay 0** and the **12:07 short**. The joint neuron recommended holding. The editor had authorized unconditional early exit for that day. The original short exited at 24,870.50; the editor would have bought it back at 25,061.75. Revealing the outcome shows $382.50 surrendered by the editor relative to the original exit.

### What the neuron learned

The sensor measures how much of the current bar's range shifted above or below the previous bar. It smooths that observation from the entry forward and scales it with volume relative to a lagged volume average. Two reward cells estimate the normalized dollar-saving direction using only previous completed sessions. Their estimated exit advantage must exceed a one-standard-error margin before the neuron requests an early exit. The margin is an abstention heuristic. [Exact weights and registered protocol](protocol.md)

| Exposed panel and execution | Eligible | Joint early exits | Joint change vs original | Editor change vs original |
|---|---:|---:|---:|---:|
| Discovery, next open | 218 | 42 | −$258.50 | −$848 |
| Discovery, extra minute | 181 | 1 | −$50 | −$800 |
| External, next open | 272 | 47 | −$200.50 | −$18 |
| External, extra minute | 252 | 0 | $0 | −$40 |

All four joint point forecasts had higher mean squared error than a zero holding-value forecast. The editor made 99 beneficial external next-open changes worth $6,209 and 75 harmful changes costing $6,227. Its fixed-entry book lost $3,839 at $6 friction, with an observed upper intrabar drawdown of $5,367.50. Both the neuron and the editor failed promotion. The replay is an inspectable research implementation, not a validated trading policy. A separate hindsight optimization establishes the economic limit of choosing among this set of rules at the start of each day. [Editor experiment](../neuron_editor/README.md) · [Hindsight bound](https://github.com/alex0204360/NQ-profitability-research/tree/research/editor-switch-budget/experiments/switch_budget)

### Reproduction

From the branch root:

```sh
python -m unittest experiments.auction_reward.test_neuron
python -m experiments.auction_reward.run experiments /tmp/mnq-reward
cmp /tmp/mnq-reward/decisions.csv.gz experiments/auction_reward/results/decisions.csv.gz
python -m experiments.auction_reward.risk experiments /tmp/mnq-reward/risk.json
python -m experiments.neuron_editor.run experiments /tmp/mnq-editor
python -m experiments.auction_reward.verify experiments /tmp/mnq-reward/verification.json
python -m experiments.auction_reward.explorer --output /tmp/mnq-reward/decision-replay.html
```

Direct reconstruction matched every cell readout and action across 923 decisions and every daily editor choice. The replay was exercised in Chromium at desktop and mobile widths, including selection, price and forecast traces, layer inspection, matched outcomes, score locking and a check for external requests. [All forecast comparisons](results/summary.json) · [Dollar attribution and risk](results/risk.json) · [Verification](results/verification.json) · [Earlier independent milestones](../cross_source_warning/HANDOFF.md)
