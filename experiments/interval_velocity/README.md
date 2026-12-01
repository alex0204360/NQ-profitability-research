# MNQ interval neurons and the cost of being one minute late

**One directional neuron passed development and failed frozen replication.** The neuron measures how fast price crosses the same 18-point interval in opposite directions and how much reported volume each crossing consumes. In January–April 2026 its trades could pay average round-trip costs of $16.50 at next-open fills or $13.05 with one extra minute. In September–November those figures fell to **$3.91 and $1.43**. The latter panel was already exposed in other studies. No candidate earned access to a genuinely unseen economic period. The 2025 holdout and registered prospective studies remain sealed.

## The trading experiment

Each intraday price lane keeps the last completed traversal in each direction. Time starts at the last close in contact with the departure boundary. A valid traversal includes an interior close. When price returns to the central half of the lane, the original neuron favors whichever direction previously crossed in at most half the time and half the total bar volume. This double agreement lost money. Its time-only control performed better. The subsequent surgery keeps a fast crossing only when it carried **more than half** the volume of the slower one. This implies a higher volume per elapsed minute on the fast leg. Both crossings must have completed within the prior 96 minutes. One decision is available per pair. The thresholds and subsequent 12-minute hold were fixed before replication. [Original circuit](commute_protocol.md) · [Surgery freeze](dense_protocol.md) · [Execution code](commute.py)

| Panel and fill | Trades / active dates | Net at $3 | Net at $6 | Net at $9 | Upper drawdown at $9 | Net at $9, best 3 dates removed |
|---|---:|---:|---:|---:|---:|---:|
| Jan–Apr development, next open | 210 / 58 | +2,835 | +2,205 | +1,575 | 714 | +695.50 |
| Jan–Apr development, extra minute | 206 / 58 | +2,069.50 | +1,451.50 | +833.50 | 834 | −110.50 |
| Sep–Nov replication, next open | 94 / 32 | +85.50 | −196.50 | −478.50 | 1,096 | −969.50 |
| Sep–Nov replication, extra minute | 94 / 32 | −148 | −430 | −712 | 1,255 | −1,240 |

At $9 the development next-open book beat entering long at every matched trigger (−$3,119), entering short (−$661), and following the last crossing (−$2,597). Its direction differed from the latest crossing on 166 of 254 pulses. On replication it still beat the long (−$1,119.50), short (−$572.50) and last-crossing (−$1,636.50) controls at next-open, yet cash earned more. The five-session circular block 95% interval for mean daily $9 net on replication was [−$38.42,+$10.08] next-open and [−$47.72,+$7.04] delayed. These are descriptive, unadjusted intervals after model selection. [Development scorecard](results/dense-development/summary.json) · [Replication scorecard](results/dense-replication/summary.json)

The one-minute delay cost $233.50 in replication. Of 94 trades under each schedule, 93 shared a decision. On those 93, later entries cost $234 and later exits cost $63. The two unmatched trades added back $63.50 in total. The mean trade-level half-difference between the better and worse schedules was $12.60 on replication and $12.53 on development. Equal trade counts alone conceal this mismatch. [Replication attribution](results/dense-replication/delay_attribution.json) · [Development attribution](results/dense-development/delay_attribution.json)

## What the other neurons established

| Frozen computation | Activation or outcome | Decision |
|---|---|---|
| An eight-bar velocity interval derived by eliminating every possible straight-line intercept | Feasible on 51.3% of eligible development minutes. Only 81 of 2,206 pulses disagreed with the end-close direction. Next-open net −$7,484 at $9. | Retire the continuation pulse. [Weights and geometry](protocol.md) |
| A break beyond the full next-price interval of a previously feasible stationary path | 174 development pulses, 163 next-open trades, −$1,774 at $9. Removing velocity extrapolation gave 455 pulses and −$2,956. | Reduces activity; still loses at both delays. [Cone code](cone.py) |
| Opposite-sign synapses addressing stored trajectories by the shape of their last three displacements | One of 1,450 received decisions cleared the estimated $9 hurdle with the uncertainty allowance. It lost $108.50 next-open. | Insufficient coverage. [Exact synapses](memory_protocol.md) |
| A sensory neuron estimates the fraction of the next 12 possible exit opens on which fees consume the gross gain whichever side was chosen | The pooled version beats clock-only and uncorrected diffusion in all eight exposed $9 panel/delay cells. At next-open in Sep–Nov, tick-corrected diffusion scores 0.023439 versus 0.023514 for the neuron. | Fails the stronger prespecified comparison. No unseen sensor window spent. [Pooled forecast](pooled_protocol.md) |
| Two boundary shocks determine the value of waiting an extra minute at both ends of a trade | For one MNQ the worst of the two nets equals their average minus the absolute difference between the entry and exit one-minute price shocks, in dollars. Synthetic checks verify the identity for both sides and all costs. | An exact accounting result. Its proposed predictive head scored 154.45 squared dollars against 153.81 for trailing range on 1,450 development forecasts. Closed after one redesign. [Derivation and readouts](latency_protocol.md) |

## Benchmarks and exposure

The comparison retains one $2/point MNQ, a $25,000 research account and the $1,500 firm drawdown ceiling. The account's precise trailing rule remains unknown. The inherited simulator marks from cash zero; adding $25,000 to equity leaves these dollar drawdowns invariant. Each fill schedule permits one nonoverlapping position. Completed-minute decisions fill at subsequent minute opens and pay $3, $6 or $9 round trip. OHLC drawdown uses the more favorable mark before the adverse mark as a conservative upper bound. There are no observed bid/ask fills in this experiment.

The older $8 predicted-value decision gate is preserved as a historical comparator. On its separate 14-session October upload and ten-bar holds it earned +$196.50 immediate and −$1,250 delayed under $6 stress, with reported bar-close drawdowns of $816.50 and $1,657. Its two-session follow-up earned +$429 and +$259.50. These cohorts, exit horizons and drawdown conventions differ. The earlier capacitor study also found a risk measurement that survived its historical screen while directional trading remained unqualified. [Original handoff](https://github.com/alex0204360/NQ-profitability-research/blob/e3bb9969a11386986bfc3d9e8065146bd646afc5/cloud-transfer/LATEST_SESSION_HANDOFF.md) · [Capacitor study](../reservoir_lab/capacitor_bridge/README.md)

The 60-date Jan–Apr and 36-date Sep–Nov 2026 panels come from pinned, previously exposed minute archives. The first source reconciles against all 4,680 five-minute groups. The second omits four sessions with one missing minute each. MNQZ3 (30 dates) and MNQZ4 (40 dates) were used only for the pooled sensory comparison in this study. Each sensory panel starts cold; scores begin after ten complete dates. All 166 admitted sessions are historical reuse. Freezing the dense book before replay on Sep–Nov yielded a within-study replication. Genuinely new economic tests in this campaign: zero. Passing would have required positive $9 net, upper drawdown at most $1,500, at least 25 trades on 15 dates, and both fill delays. The replication net failed at both delays. [Source loaders and archive provenance](../auction_memory/README.md) · [Freeze history](https://github.com/alex0204360/NQ-profitability-research/commits/research/interval-velocity-20261201/experiments/interval_velocity)

## Reproduction

Use Python 3.10+, NumPy and pandas in a checkout of this branch. For the external panel, place the two byte-pinned files in a working market directory using the acquisition commands in the ancestor's README. Discovery is embedded in the repository. The z3 and z4 adapters fetch only the named previously exposed quarterly objects and select the registered dates. The export step verifies the SHA-256 of the normalized result for all four panels. Keep raw market data outside Git. [Ancestor acquisition instructions](../auction_memory/README.md) · [Normalized hashes](prepare.py)

```bash
python -m experiments.interval_velocity.prepare external /tmp/market
python -m experiments.interval_velocity.prepare discovery /tmp/market
python -m experiments.interval_velocity.prepare z3 /tmp/market
python -m experiments.interval_velocity.prepare z4 /tmp/market
python -m experiments.interval_velocity.commute /tmp/market/external-rth.csv /tmp/dense-dev --dense
python -m experiments.interval_velocity.commute /tmp/market/discovery-rth.csv /tmp/dense-rep --dense
python -m experiments.interval_velocity.attribution /tmp/dense-rep
python -m experiments.interval_velocity.pooled /tmp/market/z3-rth.csv /tmp/pooled-z3
python -m experiments.interval_velocity.latency_phase /tmp/market/external-rth.csv /tmp/phase-dev
python -m unittest discover -s experiments/interval_velocity -v
```

The archive includes pulse and donor-derived activation ledgers, forecast outcomes, trades, daily equity changes and cost/delay summaries. A second implementation independently reconstructed all 6,249 central-lane activation rows on development and replication. It reconciled all seven dense-study books at both fill delays and all three costs, including $9 daily drawdowns. Fifteen synthetic tests cover interval geometry, crossing latches, reflection, warmup, tick boundaries, future-suffix perturbations, rank weights and the exact schedule identity. [All archived ledgers](results)
