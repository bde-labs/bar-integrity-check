# bar-integrity-check

Find broken OHLCV bars before they reach your backtest: bad OHLC order, gaps, duplicates and resample drift.

[![Checks](https://github.com/bde-labs/bar-integrity-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/bar-integrity-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

Use synthetic data only. This tool checks internal consistency only and gives no trading advice. It does not call prices or use the network.

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/bar-integrity-check bar-integrity-check --interval 1m BARS.csv

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/bar-integrity-check
bar-integrity-check --interval 1m BARS.csv

# Or clone the repository and run the module on the bundled synthetic samples
git clone https://github.com/bde-labs/bar-integrity-check.git && cd bar-integrity-check
python3 -B -m bar_integrity_check --interval 1m samples/bad.csv
bash check
```

Output of `python3 -B -m bar_integrity_check --interval 1m samples/bad.csv` (exit code 1):

```text
row 2: TEST-A: ohlc-order: low 100 is above min(open, close) 99
row 3: TEST-A: ohlc-order: low 0 is not above 0
row 3: TEST-A: ohlc-order: open 0 is not above 0
row 4: TEST-A: off-grid: ts 1700000221000 is not a multiple of 60000
row 6: TEST-A: duplicate-ts: ts 1700000280000 repeats an earlier bar
row 7: TEST-A: out-of-order: ts 1700000220000 is before the earlier ts 1700000280000
row 8: TEST-A: negative-volume: volume -1 is below 0
row 9: TEST-A: zero-volume-range: volume is 0 but high 12 is not low 9
summary: 8 findings, 0 info in 10 rows, 0 coarse rows
```

## Usage

The `ts` column is integer epoch milliseconds at the start of the interval. Convert vendor files in nanoseconds or seconds first. The CSV header requires `ts,open,high,low,close,volume`; `symbol` is optional. Each input must contain at least one bar row. Quoted extra columns may contain line breaks; row numbers count CSV records.

From this directory run:

```sh
python3 -B -m bar_integrity_check --interval 1m samples/ok.csv
python3 -B -m bar_integrity_check --interval 1m --coarse samples/coarse-ok.csv --coarse-interval 5m samples/fine.csv
```

Use `-` for standard input for either the fine or coarse file, but not both. Use `--dense` to treat gaps as findings. Fine and coarse rows both receive OHLC, time, and volume checks. Gap candidates use the prior high-water timestamp and exclude grid timestamps found later in the file. A repeated timestamp is reported as a duplicate even when other rows intervene. Session calendars are not modeled, so gaps during closed sessions appear as info lines. Not every field swap breaks the OHLC invariant: a Coinbase-order row `low, high, open, close` read as `open, high, low, close` is caught only when the swap breaks the invariant. A fine-bar bucket without a corresponding coarse bar produces `resample-missing`, even if the fine bucket is partial. Off-grid fine rows are reported but excluded from coarse aggregation. A coarse bar with missing aligned fine intervals produces `resample-incomplete`, including the final interval. Session closures can cause this finding. A `resample-mismatch` is a finding to explain, not proof of a bug, because vendors build bars differently.

Exit codes are 0 for no findings (including info-only results), 1 for findings, and 2 for input or command-line errors.

Schema references: [Databento OHLCV](https://databento.com/docs/schemas-and-data-formats/ohlcv) and [Coinbase Get product candles](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles).

## Contributing

Bug reports and rule ideas are welcome in [issues](https://github.com/bde-labs/bar-integrity-check/issues). Questions and usage notes go in [discussions](https://github.com/bde-labs/bar-integrity-check/discussions). Run `bash check` before you open a pull request; it runs the unit tests and the bundled samples.
