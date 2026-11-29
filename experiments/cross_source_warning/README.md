# The one-close warning transferred to 30 first-seen MNQ sessions

On the December 2023 Micro E-mini Nasdaq contract, 511 of 1,700 reachable warnings ended in the original reservoir neutralizing or changing sign at the next close. The preregistered learned grid reduced Brier error from **0.21083 to 0.18678** versus the control that knew whether a reversal was possible. The mean paired difference was **−0.02405**, with a five-session block 95% interval of **[−0.03057, −0.01547]**. These data met the frozen sample-size and sign criteria. Lower scores represent more accurate probabilities.

| Warning on reachable bars | Brier score | AUROC |
|---|---:|---:|
| Feasibility and historical frequency | .21083 | .473 |
| Frozen, untrained distance curve | .18717 | .711 |
| Historical grid over distance | .18678 | .712 |

The grid and fixed distance curve tracked the same relationship. Grid minus fixed curve was −.00039 [−.00125, +.00077]. On 605 bars with forecasts between 35% and 50%, the grid averaged 43.46% and 42.64% reversed. Among 882 reachable warnings issued during original positions, the grid improved Brier by .01697 over feasibility. The result supports the mathematical distance as a warning about the parent's next action. The incremental value of learning the tail remains unresolved.

![Paired differences against feasibility and the fixed curve](brier.png)

### Data and verification

All 30 preregistered dates from October 2 through November 10, 2023 had 390 valid minutes. The two implementations issued exactly 10,013 warnings with identical probabilities. A third calculation reproduced the primary counts and paired scores within 2.8×10⁻¹⁷. The 2023 cohort is first-seen historical evidence for this warning campaign. It was read after registration, not recorded live. It is now exposed.

The third-party Kaggle mirror includes CME Globex publisher ID 1, OHLCV-1m record type 33, UTC timestamps and the MNQZ3 instrument ID 34070. Its publisher leaves the upstream transformation history undocumented. An independent Portara/CQG check used different dates from the evaluation. Of 441 matched regular-session minutes across two contracts, 423 matched exactly in every OHLCV field. Median close difference was zero, 99.55% of closes were within one point, and all volumes were within the preregistered tolerance. A one-minute shift in either direction produced a four-point median close error. The observed concordance supports contract, clock and volume at the tested locations. [Admission detail](admission.json) · [Sample conventions](https://portaracqg.com/sample-data/) · [Databento schema](https://databento.com/docs/schemas/ohlcv)

### Economic control

The unmodified parent lost money at every tested round-trip cost. The warning did not alter an order.

| One MNQ | Trades | Gross | Net at $3 | Net at $6 | Net at $9 | Upper intrabar drawdown at $6 |
|---|---:|---:|---:|---:|---:|---:|
| Next open | 212 | $68 | −$568 | −$1,204 | −$1,840 | $2,317.50 |
| One extra minute | 204 | $249.50 | −$362.50 | −$974.50 | −$1,586.50 | $1,899 |

Both conservative drawdowns exceeded the historical $1,500 budget. These are historical bar fills and bounds. The scheduled February 2027 first-receipt study remains outstanding. [Frozen historical protocol](protocol.md) · [All scores and P&L](results.json) · [Prospective protocol](../reversal_hazard/prospective.md)

### Reproduction

The runners fetch hash-pinned inputs from the two public sources into the designated local cache. The repository stores aggregate findings and code.

```sh
python -m experiments.cross_source_warning.audit /tmp/mnq-source-cache /tmp/mnq-admission.json
python -m experiments.cross_source_warning.run /tmp/mnq-source-cache /tmp/mnq-transport.json
cmp /tmp/mnq-transport.json experiments/cross_source_warning/results.json
python -m experiments.cross_source_warning.verify /tmp/mnq-source-cache/q4-2023.csv --results experiments/cross_source_warning/results.json
python -m experiments.cross_source_warning.figure experiments /tmp/mnq-brier.png
```
