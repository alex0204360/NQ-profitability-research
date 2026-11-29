# A first-seen contract supports the duration forecast at next-open fills

The registered four-sum neuron estimated how long the original MNQ position would remain open after its first eligible discretionary decision. On 40 complete December 2024 contract sessions from October 1 through November 25, it passed the prespecified next-open comparison. Both forecasts began cold, used the same original trades and incorporated labels only after the original exit had occurred.

| Fill assumption | Scored trades after 20 matured labels | Scored dates | Unconditional log-MSE | Conditioned log-MSE | Paired difference, 95% interval |
|---|---:|---:|---:|---:|---:|
| Next open, primary | 179 | 36 | .93555 | .89817 | −.03737 [−.05948, −.01623] |
| Extra minute, secondary | 160 | 36 | 1.04065 | 1.01907 | −.02158 [−.04843, +.00489] |

The primary score improved by 4.0%. The conditioned next-open prediction had a median of 13.38 minutes, the unconditional prediction 12.29 minutes and the realized duration 15 minutes. Log-MSE weights proportional time errors; it does not express a mean gain in minutes or dollars. The extra-minute estimate favored conditioning, with uncertainty spanning zero. The 179 primary and 160 secondary scored trades came from 383 and 364 original positions. All 379 eligible forecasts before and after warmup reconciled to the existing duration scorer.

The archive contains publisher ID 1, OHLCV-1m record type 33, explicit UTC starts and a stable MNQZ4 instrument ID 42008411. Every one of the 15,600 scheduled minutes qualified. Independent vendor concordance was checked on files for 2022 and 2023 from this archive. A second-vendor check of the 2024 observations remains unavailable. The tested 2024 window is now exposed. This was historical transport of an occupancy model. Economic action and live first-receipt timing have separate endpoints. [Archive source checks](https://github.com/alex0204360/NQ-profitability-research/tree/research/cross-source-warning-transport/experiments/cross_source_warning) · [Frozen prospective test](../hold_work/duration_prospective.md)

[Historical registration](protocol.md) · [Coverage, daily counts and paired results](results.json)

```sh
python -m experiments.duration_transport.run /tmp/mnq-duration-source /tmp/mnq-duration-transport.json
cmp /tmp/mnq-duration-transport.json experiments/duration_transport/results.json
```
