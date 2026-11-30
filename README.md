# Bar integrity check

Use synthetic data only. This tool checks internal consistency only and gives no trading advice. It does not call prices or use the network.

The `ts` column is integer epoch milliseconds at the start of the interval. Convert vendor files in nanoseconds or seconds first. The CSV header requires `ts,open,high,low,close,volume`; `symbol` is optional. Each input must contain at least one bar row. Quoted extra columns may contain line breaks; row numbers count CSV records.

From this directory run:

```sh
python3 -B -m bar_integrity_check --interval 1m samples/ok.csv
python3 -B -m bar_integrity_check --interval 1m --coarse samples/coarse-ok.csv --coarse-interval 5m samples/fine.csv
```

Use `-` for standard input for either the fine or coarse file, but not both. Use `--dense` to treat gaps as findings. Fine and coarse rows both receive OHLC, time, and volume checks. Gap candidates use the prior high-water timestamp and exclude grid timestamps found later in the file. A repeated timestamp is reported as a duplicate even when other rows intervene. Session calendars are not modeled, so gaps during closed sessions appear as info lines. Not every field swap breaks the OHLC invariant: a Coinbase-order row `low, high, open, close` read as `open, high, low, close` is caught only when the swap breaks the invariant. A fine-bar bucket without a corresponding coarse bar produces `resample-missing`, even if the fine bucket is partial. Off-grid fine rows are reported but excluded from coarse aggregation. A coarse bar with missing aligned fine intervals produces `resample-incomplete`, including the final interval. Session closures can cause this finding. A `resample-mismatch` is a finding to explain, not proof of a bug, because vendors build bars differently.

Exit codes are 0 for no findings (including info-only results), 1 for findings, and 2 for input or command-line errors.

Schema references: [Databento OHLCV](https://databento.com/docs/schemas-and-data-formats/ohlcv) and [Coinbase Get product candles](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles).
