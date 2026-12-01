# Neuron — downside escape with a conditional extension

Neuron shorts the original downside escape and holds beyond its usual deadline while still profitable and below recent volume-weighted price. **Untouched gross, dollars per trade, and improvement over original are unmeasured.** No candidate earned the registered test. Across seven exposed panels the final decision earned **$4,046.50 gross, $16.52 per trade, +$420.50 over the original** on 245 one-contract trades. All fills are modeled minute opens with $2 per point and zero fees. The July–August 2025 file was never opened.

## Baseline and the three standout days

The baseline is auction_memory.escape.Escape with the score_downside short gate. After five complete warmup sessions it issues paired virtual quotes at eleven fixed minutes, scaled by clock-specific 12-minute span and recent range. A downside pulse requires penetration of the virtual bid by two ticks and cancellation of the untouched offer as price falls away within four minutes. The first pulse consumes its half-day slot even when positive. Only a negative pulse sells the following open. A close back at or above the issue center covers next open, otherwise cover 24 opens after entry. All 144 archived shorts across four reference panels matched on day, direction, signal, entry and exit minute, and gross dollars. The September–November 2026 subset reproduced 30 trades, $2,239 gross, $74.63 per trade. The other three exposed panels use the same code.

The table uses only information available at each signal close. Volume ratio compares two adjacent 12-minute blocks. Pressure weights each close's location within its bar (−1 to +1) by volume. Efficiency divides the block's signed displacement by summed minute ranges. The last column is the subsequent baseline outcome.

|Date in November 2026|Signal ET|Volume ratio|Pressure|Efficiency|Gross|
|---|---|---:|---:|---:|---:|
|5|10:01|1.03|−.34|−.23|$556.50|
|5|14:49|1.14|+.41|+.27|$441|
|19|10:25|1.41|−.46|−.45|$435|
|19|13:14|.81|−.25|−.30|−$104.50|
|20|10:01|.95|+.17|+.17|$714|
|20|14:03|1.29|+.09|+.04|$534|

The six trades made $2,576, leaving −$337 across the other 24. Strong selling pressure preceded two winners. Three winners followed net upward displacement and positive pressure even though the last bar completed a downside escape. On other days in this same panel the 12 positive-pressure entries lost $224 and the 12 remaining entries lost $113. Across all seven panels excluding the standout dates, positive pressure preceded $1,662 gross on 94 trades and nonpositive pressure −$612 on 145. The distinction appeared elsewhere, but it did not isolate the big dates. Signed close location estimates price response, not aggressor-side volume.

## What changed at identical fills

|Design on seven exposed cohorts|Trades|Gross|Added trades' dollars|Changed trades' delta|Skipped trades' delta|Delta excluding best 3 incremental dates|
|---|---:|---:|---:|---:|---:|---:|
|Original|245|$3,626|—|—|—|—|
|Midday absorption|266|$3,660|+$34|$0|$0|−$191|
|Failed rally|272|$3,869|+$243|$0|$0|−$332|
|Conditional extension|245|$4,046.50|$0|+$420.50|$0|−$304.50|

The final design changed 62 exits and retained 183 trades exactly. At the original deadline, and on each subsequent completed bar, it continues only while the close is below both the entry fill and trailing 12-minute volume-weighted typical price. It retains the center exit throughout and caps holding at 48 minutes and 15:55 ET. Its gross gains over original were $237.50 on Jan–Apr 2026, $97.50 on Sep–Nov 2026, $14 on Z3, $113.50 on Z4 and $96 on H3. It surrendered $12 on M4 and $126 on H4.

**Where my reasoning failed.** I used disagreement between pressure and displacement to infer absorption; 21 trades produced $34 and the 13 shorts lost $82. I then required a visible rally to break on above-average volume. The 16 early covers cost $537; the 11 deadline holds earned $780. Finally I treated profitability at the deadline as evidence of remaining selling pressure. The original's $10,134.50 on deadline trades was already earned by then. The extension found incremental dollars on five panels, but September 28 and February 23, 2026 and February 2, 2023 contributed $725 of the $420.50 gain. The gain did not survive the concentration check. None of these outcomes supports a fresh performance claim.

## Local execution

From the repository root, with Python, NumPy, pandas and curl:

~~~sh
python -m experiments.post_fill.fetch /tmp/market
python -m experiments.neuron_response.replay /tmp/market /tmp/neuron
python -m experiments.neuron_response.replay /tmp/market /tmp/absorption --design absorption
python -m experiments.neuron_response.replay /tmp/market /tmp/failed-rally --design failed_rally
python -m experiments.neuron_response.stream < finalized-rth-bars.jsonl
~~~

Input lines have date (YYYY-MM-DD Eastern), minute (570 to 959), open, high, low, close and volume. Feed contiguous finalized minute bars for each complete regular session, including five historical warmup sessions. Restart by replaying history. The output is the target for the following open, −1 short or 0 flat. Price and volume data come from the parent's pinned free downloads and embedded minute replay. The five-minute companion file is used only by the inherited source validation. No broker orders are submitted.

Each of first/, second/ and third/ contains both policies' fill ledger with pre-entry features and their matched attribution. Inactive dates contribute zero to both policies. The original data, experiments and prospective registrations are inherited without edits.
