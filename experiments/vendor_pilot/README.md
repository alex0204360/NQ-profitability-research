# Official samples identified the contract and clock but yielded zero full sessions

The pinned Portara samples each contained 1,000 actual records. The December 2022 contract had 387 of 390 cash-session minutes on December 6, starting three minutes after the open. The December 2023 contract had 54 cash-session minutes on December 14 and one minute on December 15. Neither sample qualified. Under the frozen protocol the pilot issued zero forecasts. No performance figure is available from this study.

The public individual-contract sample layout gives OHLC, tick count and trade volume in that order. The discrete files add the contract, date and time prefix. They use exchange-local start-of-bar time, Chicago for MNQ. The last field is trade volume. Both files passed the pinned identity and structural checks. [Sample conventions](https://portaracqg.com/sample-data/) · [MNQ format and time zone](https://portaracqg.com/wp-content/uploads/portara-formats/MNQ-int.html)

[Prespecified eligibility](protocol.md) · [Full coverage and file hashes](coverage.json)

```sh
python -m experiments.vendor_pilot.audit /tmp/mnq-portara-coverage.json
cmp /tmp/mnq-portara-coverage.json experiments/vendor_pilot/coverage.json
```
