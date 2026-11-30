# MNQ auction memory and risk research

**Two frozen risk forecasts passed separate historical contract tests. The directional candidates have yet to establish an after-cost edge.** Both observers run locally on finalized one-minute bars. They issue forecasts before the modeled entry and update their learned state only after a complete session.

### What survived a new contract

| Frozen question | First-scored contract | Result at the next open |
|---|---|---|
| How much price range will a 12-minute position experience? | March 2024 MNQ, Jan 2–Feb 29. Five warmup sessions, 36 scored. | Across 1,044 forecasts, squared log-span error was **0.13432**, versus 0.17150 for the same clock on prior dates, 0.21092 for the latest 12-minute span and 0.14664 for their blend. Mean forecast $58.19, realized $62.16, median absolute dollar error $13.31. |
| How likely is a $75 adverse liquidation mark at $9 friction? | March 2023 MNQ, Jan 3–Feb 28. Ten warmup sessions, 29 scored. | Across 841 forecasts, 214 of 1,682 hypothetical equally weighted long/short exposures breached. Forecast rate **13.69%**, observed **12.72%**. Brier score **0.10259** versus 0.11185 for trailing frequency and 0.10997 for the last 12-minute range. A simpler 24-minute average-range control scored **0.10212**. |

The span circuit learns the usual movement at each time of day and measures how the last 24 individual minute ranges depart from their own clock baselines. It carries three quarters of that log deviation into the impending exposure. One MNQ is $2 per point. Its dollar span equals long and short maximum adverse excursions added together, subject to a one-tick floor. The tail circuit stores adverse excursions measured in forecast-span units and queries its last 20 completed forecast dates. It reports risk for a position whose side is equally likely to be long or short. A breach uses bar extrema and includes modeled round-trip friction.

The paired five-session bootstrap on MNQH4 gave phase-minus-clock and phase-minus-recent error intervals of [−0.05813, −0.01940] and [−0.08997, −0.06268]. On MNQH3 the $9 Brier intervals were [−0.01447, −0.00499] and [−0.01128, −0.00367] for the corresponding two primary controls. The difference versus 24-minute average range was +0.00047 [−0.00065, +0.00168]. That simpler control also won on both exposed 2026 panels. The evidence supports scaling the adverse-risk estimate by recent activity; it gives no reason to prefer the more complex scale for this probability. Both delays and all three friction levels are archived. [Range trial](results/mnqh4/range.json) · [Independent reconstruction](results/mnqh4/verification.json) · [Tail trial](results/mnqh3/summary.json) · [Span protocol](adaptive_protocol.md) · [Tail protocol](tail_protocol.md)

### What happened to trading expectancy

The table gives net dollars after **$9 per round trip**. Each pair shows next-open and one-extra-minute fills. The two 2026 panels were already used elsewhere in the repository. The initial entry networks were frozen before development scoring; the sign reversal was chosen after its development losses were known.

| Policy | Jan–Apr, 60 sessions | Sep–Nov, 36 complete sessions | Sep–Nov upper drawdown |
|---|---:|---:|---:|
| Wait for a breakout retest and continuation | −1,174.50 / −1,236 | −577 / −1,091 | 1,150 / 1,532.50 |
| Retain breakout direction after a deep return | +1,362 / +1,560 | −1,751 / −2,122 | 1,777.50 / 2,189 |
| Use matured shadow trades to learn the sign | +1,264.50 / +1,723.50 | −813 / −556.50 | 1,085 / 805.50 |
| Couple predicted span to four signed reward cells | 0 / 0 | 0 / 0 | 0 / 0 |
| Exit when projected span is spent with little displacement | +1,381 / +1,356.50 | −1,163 / −1,579 | 1,214.50 / 1,707.50 |

The retained-direction rule fired the same trades as fading the latest candle body at its trigger times. It offered no additional directional discrimination there. On transfer, 65 next-open trades returned −$1,361 / −$1,556 / −$1,751 at $3/$6/$9. The adaptive-sign neuron took only 14 trades. The reward cells found zero entries clearing their uncertainty allowance and $9. On the qualified, matched exit cohort the spent-span neuron saved $157.50 at the next open and $204.50 with an extra minute on transfer, but surrendered $138 with delayed fills in development. The portfolio missed its economic screen. The original repository reservoir lost $3,821 at $6 on the same 60 external sessions; its registered prospective studies are separate. [Initial entry rules](protocol.md) · [Direction surgery](surgery.md) · [Reward cells](settlement.md) · [Exit trial](exit_protocol.md) · [Detailed activation, trade and daily ledgers](results) · [Original reservoir comparison](../hold_work/README.md)

### Run the observers locally

From the repository root, or from an extracted local kit, use Python 3.10+ and a JSONL file of finalized bars. Each line contains an Eastern session date, minute of day, tick-aligned prices and integer volume. For example, the 09:30 minute can be encoded as follows.

```json
{"date":"2026-11-30","minute":570,"open":20000,"high":20001,"low":19999,"close":20000.5,"volume":100}
```

Supply complete 09:30–15:59 ET sessions in chronological order. A connected feed can pipe one line per completed bar to stdin. With cold memories the range observer starts on session six and the tail observer on session eleven. The optional range checkpoint contains 390 learned minute weights and 58 horizon weights from 36 exposed sessions ending Nov 25, 2026. Use it only on later dates. Cold start is required to reproduce each historical comparison.

```bash
python -m experiments.auction_memory.range_observer bars.jsonl
python -m experiments.auction_memory.range_observer later-bars.jsonl --load-state experiments/auction_memory/results/transfer/range_state.json --save-state next-state.json
python -m experiments.auction_memory.tail_observer bars.jsonl
python -m experiments.auction_memory.paper bars.jsonl --delay 1 --cost 9
python -m unittest discover -s experiments/auction_memory -v
```

The paper command demonstrates the retired retained-direction hypothesis and emits modeled intents and fills. The range and tail commands emit estimates. The experiments have no broker connection. Minute opens, highs and lows are reference prices; neither queue position nor executable bid/ask path was observed.

### Evidence and reproduction

The full branch supplies scoring code and gzip ledgers. Offline research replay uses NumPy and pandas. The 2026 minute and five-minute files must match their repository SHA-256 values. The dates omitted from the 40-session discovery archive were Sep 17, Sep 22, Oct 2 and Oct 7 (389 of 390 minutes each). The independent Q1 files are fixed-symbol historical extracts from a public mirror. The minute convention and publisher IDs agree with the previously audited archive; those checks do not independently certify each 2023 or 2024 observation. These first-scored contract tests are historical, and no future-session trading P&L has been claimed. Previously sealed data and prospective trials remain available under their original protocols.

```bash
mkdir -p market
base=https://raw.githubusercontent.com/axb0306/cme-futures-ohlc/60abd3fb6369c6ce0b6a4a65b0f2562fc96b1264/MNQ
curl -fL "$base/MNQ_1min_20260120_20260415.csv" -o market/MNQ.csv
curl -fL "$base/MNQ_5min_20260120_20260415.csv" -o market/MNQ_5min.csv
python -m experiments.auction_memory.run external market /tmp/auction-entries
python -m experiments.auction_memory.score_return discovery market /tmp/auction-returns
python -m experiments.auction_memory.score_adaptive external market /tmp/auction-adaptive
python -m experiments.auction_memory.score_settlement discovery market /tmp/auction-settlement
python -m experiments.auction_memory.score_exit discovery market /tmp/auction-exits
python -m experiments.auction_memory.score_tail external market /tmp/auction-tail
```

The two independent trial receipts contain exact download URLs, byte sizes, SHA-256 hashes and coverage. To reproduce the tests, obtain the named CSVs with the HTTP Range header spanning bytes zero through size minus one, then run the following commands. The independent reconstruction checks the archived row-level forecasts. [MNQH4 receipt](results/mnqh4/admission.json) · [MNQH3 receipt](results/mnqh3/admission.json)

```bash
python -m experiments.auction_memory.contract_range market/MNQH4-q1.csv 9835c5503a7eac9a82230da178cfe059d6084bb3e9030aa52e189ea99739651a /tmp/mnqh4
python -m experiments.auction_memory.verify_range --source market/MNQH4-q1.csv --out /tmp/range-verification.json
python -m experiments.auction_memory.score_tail mnqh3 market/MNQH3-q1.csv /tmp/mnqh3 --sha256 2ddbb4e046a1119a8a482cdaba21fb538e9999a87a7b323aeafeb265e80ee91b
```
