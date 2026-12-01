# Short an escape only after six closes below its center

**Frozen historical test failed.** The filter improved the decision to take or skip a short. Its retained trades could not reliably pay $9. Freeze d87b0ab precedes retrieval of the named MNQM4 file. The original downside experiment remains retired under its own protocol.

| MNQM4 fill | Cost | Net | Net/trade | Net excluding best 3 dates | Upper drawdown | 95% mean daily net interval |
|---|---:|---:|---:|---:|---:|---|
| Next open | $3 | 146.50 | 5.43 | −243 | 466 | [−12.21, 19.87] |
| Next open | $6 | 65.50 | 2.43 | −309 | 508 | [−14.01, 17.55] |
| Next open | $9 | −15.50 | −0.57 | −375 | 551 | [−15.85, 15.37] |
| Extra minute | $3 | 214.50 | 7.94 | −182 | 440.50 | [−9.88, 20.37] |
| Extra minute | $6 | 133.50 | 4.94 | −248 | 482.50 | [−11.69, 18.03] |
| Extra minute | $9 | 52.50 | 1.94 | −314 | 524.50 | [−13.56, 15.76] |

Five initialization sessions followed by 39 scoring sessions, 19 active dates and 27 trades at each delay. Gross expectancy was $8.43 / $10.94. The unrestricted same-clock control sold 39 times and lost $364.50 / $266.50 at $9. Skipping 12 trades saved $349 / $319, including $108 saved friction per delay. Paired 95% intervals for daily savings were [$1.28,$16.95] and [$2.87,$13.71]. The $1,500 objective passed in all six scenarios. Deleting three dates erased all positive results. A filter can identify shorts worth skipping while leaving too little return on the rest. No second candidate or post-test parameter sweep was run. This window is now exposed.

## Evidence and local replay

See [exposed attribution](exposed.csv), [frozen protocol and variant record](protocol.md), [decision code](study.py), [all scorecards](mnqm4/score.json), [decision ledger](mnqm4/decisions.csv.gz), [trade ledger](mnqm4/trades.csv.gz), [daily ledger](mnqm4/days.csv.gz) and [source receipt](mnqm4/admission.json). Exact session-end scale weights are in [weights by date](mnqm4/weights_by_session.json.gz). Use only prior completed sessions for decisions. Decision.step consumes finalized bars in order, with scale.finish called after each full session as in run(). The replay uses observed minute opens and modeled dollar friction. Executable quotes and queue positions were unavailable.

From the repository root with NumPy and pandas installed:

```bash
url=$(python -c 'from experiments.escape_survival.study import URL; print(URL)')
curl -fLsS -H 'Range: bytes=0-7508098' "$url" -o /tmp/MNQM4.csv
echo 'fbe03d9ff49e461f8c430fe772e32230847546e68219250907a16d95ecff3367  /tmp/MNQM4.csv' | sha256sum -c -
python -m experiments.escape_survival.study /tmp/MNQM4.csv /tmp/escape-score
python -m experiments.escape_survival.verify /tmp/MNQM4.csv /tmp/escape-score
```
