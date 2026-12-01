# Stay flat after a reclaimed downside escape

The one-contract reclaim long lost **$7.35 per trade** at the next open and **$12.41** one minute later, after $9 round trip. On 46 trades across 42 active dates, the respective 95% intervals for mean net per scoring date were [−$5.07, $2.62] and [−$6.20, $1.97]. The evidence does not establish positive expectancy. No candidate earned a freeze or fresh data.

## Where the move occurred

Across the same 245 downside pulses in seven exposed windows, the fall from the original issue center to the first open after the pulse was worth $9,376.50 at short MNQ point value. That move had already happened when the parent could fill. Selling there and covering at the first open after six confirmation closes would have captured a further $1,954.50 gross in total. A trader waiting for those closes could only participate from that latter open. From there to the fixed 18-minute exit, unrestricted shorts earned $866 gross and lost $1,339 after costs. Delaying just the short entry cost $228.50. Delaying just the cover saved $583.50. Moving both lost $984 net. These are matched price differences on the same events.

The three largest short-book dates were Nov 20 and Nov 5, 2026, and Mar 5, 2026. They contributed $1,090, $937.50 and $268 at the next open, and $1,047, $993 and $312.50 delayed. Next-open net on the 2026 discovery replay alone was +$1,442.50. The other six panels together lost $2,781.50. Across all panels even the shorts that stayed below center for six closes lost $409.50 in morning slots and $187 in afternoon slots at the next open. Those that touched or crossed center lost $523 and $219.50 respectively. The event, date and regime ledgers give both delays by panel.

Repricing the original center-exit rule separately on its four archived panels explains why its deadline group looked attractive. Grouped by the original next-open exit, deadline shorts earned $7,144 and earlier exits lost $4,977.50. On those same 144 events, delaying only entry cost $354 overall. Moving the original exit one minute later added $516. Re-evaluating the center-exit schedule with delayed execution added another $186.50. The last term changes the actual exit clock and cannot be attributed to the exit-open price one minute later alone. Deadline membership depends on the subsequent path and the exit rule.

## The covering hypothesis

A recovery through the original center could leave breakdown sellers covering over the following minutes. The registered rule buys at the first open after the sixth close when that close reaches or exceeds the center. The same-clock control buys all 245 pulses. Both hold for 18 minutes, keep the original slot consumption and carry one contract. Flat earns $0.

| Exposed panel | Role | Trades | Next-open net | Delayed net |
|---|---|---:|---:|---:|
| 2026 external | Selection | 10 | −$204 | −$214 |
| 2026 discovery replay | Selection | 7 | −$183.50 | −$288.50 |
| MNQZ3 | Historical transfer | 4 | $23.50 | −$10.50 |
| MNQZ4 | Historical transfer | 2 | −$70.50 | −$52.50 |
| MNQM4 | Historical transfer, informed hypothesis | 9 | $137 | $84.50 |
| MNQH3 | Historical transfer | 4 | −$183 | −$157.50 |
| MNQH4 | Historical transfer | 10 | $142.50 | $67.50 |
| **Pooled** | | **46** | **−$338** | **−$571** |

Skipping 199 buys saved $2,733 / $2,855 relative to the control's −$3,071 / −$3,426. Gross per retained trade was only $1.65 / −$3.41. On the matched longs, moving just the buy one minute later added $96 while moving just the sale one minute later cost $329. The pooled paired 95% daily advantage intervals were [−$2.78, $25.34] / [−$2.08, $25.38], including inactive dates. The 29 morning buys lost $372 / $545.50, and the 17 afternoon buys made $34 / lost $25.50. A reclaim on M4 was consistent with covering, but both 2026 panels lost money and the tape cannot identify who bought.

The three best dates were Nov 2, 2026 ($313.50 / $316), Feb 7, 2024 ($178 / $177.50) and Mar 3, 2026 ($135.50 / $126). Removing them left −$965 / −$1,190.50. Chronological upper intratrade drawdowns were $681 / $718. Both delays cleared the 35-active-date, two-profitable-panel, paired-dollar and drawdown requirements, but missed the 75-trade minimum and both absolute-net requirements. The 255 scoring dates include inactive dates. All seven panels were exposed during reconstruction. Intervals describe the exposed sample and do not adjust for selecting the hypothesis.

Ledger conclusion. This single variant failed. After price reclaimed the center, avoiding continued short exposure did not imply enough further buying to pay for a long. Changing the reclaim threshold or clock would reuse the same prediction. The search stopped here.

## Local reproduction

From the repository root with Python, pandas, NumPy and curl:

~~~sh
python -m experiments.post_fill.fetch /tmp/market
python -m experiments.post_fill.attribution /tmp/market /tmp/post-fill
python -m experiments.post_fill.replay /tmp/market /tmp/post-fill
python -m experiments.post_fill.verify /tmp/market /tmp/post-fill
~~~

Decision.step in replay.py consumes one finalized RTH minute at a time. Use prepare's session-end scale update. The decision, control and execution paths are the same for every panel. The parent Escape, PhaseScale and cancel_due implementations are inherited from bb07f82. The scale uses prior session clock memory (EMA 7/8) plus 0.75 times the recent minute log-range deviation. Full numeric session-end states are in results/weights.json.gz. No directional weights were fitted.

Downloads are byte-pinned in downloads.json. sources.py applies the parent admission receipts for named contracts and the original SHA-verified loaders for the 2026 archives. The discovery source is the embedded OHLCV replay; incomplete sessions are excluded. The tick audit covers an already represented date. Each panel initializes independently using five admitted dates. The historical 2026 archives have different provenance from the named contracts. Modeled market fills use minute opens and fixed dollar friction. The available bars cannot establish bid/ask, latency, queue position or the order of intrabar extremes. Upper drawdown assumes favorable then adverse extrema while positioned.

The replay checks each decision against the simulator, verifies quantities, clocks, cost and daily cash, and writes all decisions, trades, daily P&L and interval estimates. verify.py separately reparses the vendor CSVs and embedded HTML, checking 582 rule/control trade rows and both archived schedules for 144 parent events. See protocol.md for the chronological registration and results/ for the row-level evidence.
