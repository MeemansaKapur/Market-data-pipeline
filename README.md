# Market Data Pipeline & Quality Monitor

An idempotent EOD pipeline for NSE equities: download the daily UDiFF bhavcopy, keep the exact bytes, parse
to a canonical schema, run validation rules (quarantine, never drop), adjust for corporate actions, and
store date-partitioned Parquet that DuckDB queries in one line. A real-time extension captures crypto
trades over a websocket and builds 1-minute bars with gap detection and lag metrics.

**Every number below was measured on real data**: one year of NSE files (2025-12-01 to 2026-12-04) and a
1-hour live Binance trade stream. The sources are `reports/quality_summary.md`, `reports/benchmarks.json`,
`reports/reconciliation.json` and `reports/realtime/`.

## Results

| What | Number |
|---|---|
| Trading days processed | **251** (every trading day in range; 0 failures) |
| Rows / symbols | **866,545 rows**, **5,515 symbols** (3,041 in EQ series), 125 series |
| 1-year backfill, end to end from raw | **42.5 s** (median **0.16 s/day**, p95 0.22 s) |
| 1-year backfill including polite download | ~4.5 min per source (1 request/s, 267 requests) |
| Re-running the whole year | **0 days processed, 6 ms** (manifest + checksums) |
| Validation rules | **9 rules + file-level schema check** |
| Rows quarantined (ERROR) | **14 (0.0016%)**, all one explainable source quirk (see findings) |
| Rows kept with warnings | **1,249 (0.144%)**, down from 0.331% after tuning thresholds on real data |
| Reconciliation vs a second NSE product | **824,870 rows, 0 mismatches** in close / volume / trades / turnover, all 251 days |
| Corporate actions | **110 split/bonus events**, **110/110 confirmed by price**; fake ex-date crashes (< -30%) **102 → 0** |
| Holiday calendar check | 16/16 holidays had no file; 2/2 Sunday special sessions had one; 0 unexplained gaps |
| Storage (same clean data) | CSV 114.8 MB → Parquet 68.2 MB (1.7×); monthly-compacted Parquet 33.2 MB (3.5×) |
| Query: 1 year × 3,041 EQ closes → matrix | pandas parsing raw NSE zips 0.46 s · pandas over CSVs 0.22 s · **DuckDB over Parquet 0.09 s** |
| Partition pruning | 1-month query reads **20 of 251 files**; 17 ms vs 112 ms for the full year |
| Real-time (V3), 1 hour, 6 symbols | **269,900 trades, 0 lost (by trade ID)**, p99 lag 247 ms, peak 2,037 msg/s; **350/350 bars match the exchange** |
| Tests | **83 offline tests** + 1 opt-in live test; coverage `validation/` 99–100%, `storage/` 92–100% |

## Findings from the real data (the interesting bugs)

1. **NSE's `PrvsClsgPric` is not adjusted for corporate actions.** My first design derived splits from
   `yesterday's close / today's PrvsClsgPric`. On ANGELONE's 1:10 split (26 Feb 2026) the ratio was exactly
   1.0, and the same held for every one of the 40 largest overnight drops. I dropped that approach and switched to NSE's
   own corporate-action file (`bc*.csv` inside the daily PR bundle).
2. **On holidays, NSE serves yesterday's file under today's name.** `sec_bhavdata_full_26012026.csv`
   (Republic Day) is byte-identical to 23 Jan's. That happened on 16/16 holidays. A loader without a
   date check would insert a duplicate day. Both parsers reject a file whose internal date doesn't match.
3. **Corporate-action announcements get revised.** AJMERA's split was announced for 15 Jan 2026. 15 Jan then
   became a holiday (Maharashtra municipal election), and later bundles moved it to 14 Jan. Rule: an action is
   *active* only if it is still listed in the last bundle before its ex-date. That held for 120/121 factor actions;
   the one exception is exactly the superseded AJMERA entry.
4. **Same-day split + bonus.** BHARATRAS, BESTAGRO, DELPHIFX, AHCL and others did both on one ex-date.
   Their factors must be multiplied (BHARATRAS: 0.5 × 0.5 = 0.25; observed price ratio 0.268).
5. **Purpose strings are free text.** Real spellings include `FV SPLT FRM RS 10 TO 1` (no currency),
   `RGHTS`/`RHTS`/`RGTS`, `DIV/SPDV`, `INTDVSPDV`, `DISTRIBUTN`, `CAP RED`. `SCH AGMT-BONUS NCRPS 3:1` is a
   *preference-share* bonus and must not adjust equity prices. All of these are now in tests.
6. **Tick sizes, tuned against data:** the main board follows NSE's price-band schedule, but the band is
   fixed from the previous month-end close (off-grid rate 3.0% → 2.0%). ETFs (`INF…` ISINs) trade at ₹0.01. The
   **SME platform (SM/ST) uses a flat ₹0.05 at every price** (100% of SME prices are on that grid).
7. **`T0` series (same-day settlement) closes outside the T0 high/low.** All 14 quarantined rows are
   this. The close is evidently not a T0 trade price. This is the quarantine working as intended: Ops decides.
8. **Partition granularity costs compression.** Daily partitions repeat the reference strings (name, ISIN,
   symbol) every day, which is about 31% of each file. The same rows compacted by month take 33 MB instead of 68 MB.

### Threshold tuning (rows flagged over the year, before → after)

| Rule | Before | After | Change made (in `config/pipeline.yaml`) |
|---|---|---|---|
| `on_tick_grid` | 1,758 | 755 | SME flat ₹0.05 tick (`tick_by_series`) |
| `stale_price` | 928 | 416 | Exempt ETFs: liquid ETFs are priced flat by design (LIQUID was flagged 242 days) |
| `price_jump` | 182 | 78 | Exempt rights entitlements (ISIN security type `20`); merger/demerger/rights explain a jump |
| `missing_vs_prev_day` | 12,894 (51/day) | 4,351 (17/day) | Only symbols that traded in each of the previous 5 sessions |

Residual `on_tick_grid` hits cluster on stocks near a band edge (WIPRO near ₹250, CERA near ₹5,000) for one
month at a time. NSE's tick revision date evidently differs slightly from the month-end assumption.

## Architecture

```
            ┌───────────────┐    ┌──────────────┐    ┌──────────────┐    ┌──────────────┐
 NSE ──────►│ Fetcher       │───►│ Raw (bronze) │───►│ Parser →     │───►│ Validator    │
 archives   │ polite httpx, │    │ exact bytes, │    │ canonical    │    │ 9 rules,     │
            │ retry transient│   │ 404 cache    │    │ schema       │    │ paise maths  │
            └───────────────┘    └──────────────┘    └──────────────┘    └──────┬───────┘
                                                                                │
   NSE PR bundle (bc*.csv) ─► CorporateActionStore ──(explains jumps)───────────┤
                                     │                                          ▼
                                     │ factors                 ┌───────────────────────────────┐
                                     ▼                         │ Silver: clean (warn_flags)    │
                            ┌──────────────────┐   rebuild     │ + quarantine (reasons)        │
                            │ Gold: adjusted   │◄──────────────│ Parquet, trade_date=YYYY-MM-DD│
                            │ symlink-swapped  │               └──────────────┬────────────────┘
                            └────────┬─────────┘                              │
                                     └──────────► DuckDB  MarketData.get_bars(...)
   sec_bhavdata_full ─► reconcile (parity check)        Daily report: reports/daily/*.md
   Orchestration: Prefect flow (fetch retries 3× 30s/2m/8m; parse/validate never retry; alert file on failure)
```

| Layer | Path | Rebuildable from |
|---|---|---|
| Bronze | `data/raw/<source>/<yyyy>/<yyyymmdd>__<original name>` | NSE (never edited) |
| Silver | `data/silver/{equities,quarantine}/trade_date=…/part-0.parquet` | bronze |
| Reference | `data/silver/reference/corporate_actions.parquet` | bronze PR bundles + manual CSV |
| Gold | `data/gold/equities → _versions/<id>/equities/trade_date=…` | silver + factors (0.5 s) |

### Key guarantees and where they live

- **Atomic writes** (`storage/partition_writer.py`): write to `_staging/<uuid>/`, then a single `os.rename`
  (new partition) or `os.replace` (existing). A crash leaves the old partition or the new one, never half a file.
  Gold is published by atomically swapping a symlink.
- **Idempotency** (`pipeline.py`, `storage/manifest.py`): skip a day if the raw checksum and code version are unchanged.
  The code version hashes the source plus the validation and corporate-action config, so changing a rule reprocesses
  from raw with no refetch.
- **Backfill as a set difference**: `todo = trading_days(start, end) − processed_days(code_version)`. It is
  order-independent, crash-safe, and fills holes in the middle.
- **Quarantine, don't drop**: `rows_in == rows_clean + rows_quarantined` is asserted in tests for every day.
- **Prices compared in integer paise**, never with float `==` (`validation/rules.py::paise`).
- **Retry only what's transient**: network errors, 5xx, 429 and "not published yet" retry. 404 for old dates, 403,
  and every parse or schema error do not.
- **Bot protection respected**: the `www.nseindia.com` JSON APIs (holidays, corporate actions) sit behind
  Akamai and return 403 to scripts. This project doesn't try to get around that. It uses only the public archive
  host, at 1 request/s, and caches every file.

## Real-time (V3)

`mdp stream --seconds 3600` subscribes to Binance's public trade stream for 6 symbols. The path is an asyncio producer,
then a bounded queue, then the consumer: gap detector, 1-minute bar builder, and buffered Parquet writes (every 10 s or
5,000 trades, one folder per UTC hour). Binance trade IDs are sequential per symbol, so **missing IDs prove data
loss** rather than just suggesting it. Lag = local receive time − exchange trade time.

| Measure (1 hour, 6 symbols: BTC, ETH, SOL, BNB, XRP, DOGE vs USDT) | Result |
|---|---|
| Trades captured and written to Parquet | **269,900** in 3,610 s (437 files, 362 one-minute bars) |
| Throughput | **74.8 msg/s average, 2,037 msg/s peak** (one-second bucket) |
| Data loss, proven by sequential trade IDs | **0 missing** on every symbol (BTCUSDT 130,133 received = 130,133 expected by ID) |
| Dropped on full queue / max queue depth | **0** / 892 of 100,000 |
| Duplicates / out of order / late trades | 0 / 0 / 0 |
| Reconnects / quiet periods (no trade for 30 s or more) | 0 / 0 |
| Lag (receive time − exchange trade time) | **p50 43 ms · p90 117 ms · p99 247 ms · p99.9 334 ms · max 484 ms** |
| Our 1-minute bars vs Binance's own 1-minute klines | **350 / 350 full minutes match exactly**: open, high, low, close, volume and trade count |

A 20-second smoke test run before the hour gave the same picture: 404 trades, 0 missing, p50 41 ms, p99 206 ms.
A dry run of the bar reconciliation at the 25-minute mark matched 140/140 minutes.

## How to run

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev,flows]"
export PYTHONPATH=src          # see note below

python -m mdp.cli backfill 2025-12-01 2026-12-04   # fetch (cached) + validate + write silver
python -m mdp.cli adjust                           # corporate actions → gold
python -m mdp.cli reconcile 2025-12-01 2026-12-04  # parity vs sec_bhavdata_full
python -m mdp.cli bench                            # storage/query/backfill benchmarks
python -m mdp.cli summary                          # reports/quality_summary.md
python -m mdp.cli run-day 2026-12-04 [--force]
python -m mdp.cli stream --seconds 3600 && python -m mdp.cli stream-reconcile
python -m mdp.flows run 2026-12-04                 # Prefect flow (temporary local server)
python -m mdp.flows serve                          # schedule: 19:00 IST Mon-Fri

python -m pytest                 # 83 offline tests (fixtures are real NSE files)
python -m pytest -m network      # 1 live test against NSE
```

One-line query for a quant:

```python
from mdp.storage.query import MarketData
md = MarketData("data")
md.get_bars("ANGELONE", "2026-02-01", "2026-03-31", adjusted=True)   # no fake -90% on 26-Feb
md.close_matrix("2025-12-01", "2026-12-04", adjusted=True)            # 251 × 3,041 in ~0.1 s
md.sql("SELECT symbol, reasons FROM {quarantine} WHERE trade_date = DATE '2026-04-23'")
```

> **macOS + Python 3.14 note:** this folder sits on the Desktop, and macOS keeps setting the `hidden` flag on the
> editable-install `.pth` file. Python 3.14 skips hidden `.pth` files, so `import mdp` fails. Setting
> `PYTHONPATH=src` avoids it (pytest already sets `pythonpath = ["src"]`).

## Tests (83 offline + 1 live)

| File | What it proves |
|---|---|
| `test_rules.py` | Each rule flags exactly its one bad row in a hand-built frame; paise vs float; tuned behaviours |
| `test_parser.py` | Golden-file parse of 2 real NSE days; renamed column / wrong date / non-numeric / corrupt zip → `SchemaError`; holiday stale file rejected |
| `test_storage.py` | Crash during new partition, during replace, and mid-Parquet-write → no partial data visible; manifest; raw cache + 404 cache |
| `test_pipeline.py` | 6 real days: same day twice → identical output and manifest unchanged; delete 3 random days → backfill restores exactly those 3 (and fetches only those); code or source change → reprocess; holiday vs missing file; corrupt row → quarantined |
| `test_corporate_actions.py` | Real purpose spellings; real ANGELONE bc row; same-day split+bonus; revised ex-date superseded; manual override; adjuster removes the fake crash; gold version swap |
| `test_reconcile_calendar.py` | Two NSE products agree on a real day; calendar incl. Sunday special session |
| `test_flows.py`, `test_http_and_stream.py` | Retry policy (transient retried, schema/bug not); mocked HTTP retries; stream Parquet writes, bars, completeness, lag |
| `test_realtime.py` | Bar OHLCV and watermark close, late trades counted, ID gaps / duplicates / out-of-order, lag percentiles |

## Known limitations (deliberate scope)

- **Demergers and rights issues are detected, but prices are not adjusted for them.** In the year: 12 demergers
  (VEDL, HEG, TRIVENI…) and 57 rights. They explain the price jump, so no false alert, but an adjustment needs the
  company's cost-split ratio or the issue price, which this feed doesn't carry. Dividends are not adjusted either:
  gold is a price-return series. Total-return is a separate, explicit choice.
- The holiday list is maintained by hand (the NSE holiday API is bot-protected). `mdp calendar-check` and the
  summary report verify it against what was actually published.
- Daily partitions trade compression for atomic per-day rewrites. Compacting closed months is the next step
  (measured: 68 → 33 MB).
- Lag includes local clock offset versus the exchange clock. Percentiles are comparable run to run, but the absolute
  values carry that offset.

## Layout

```
config/{pipeline.yaml, holidays.yaml, corporate_actions_manual.csv}
src/mdp/
  sources/{base,http,nse_bhavcopy,nse_corporate_actions,factory}.py
  validation/{rules,validator,report}.py
  corporate_actions/{store,adjuster}.py
  storage/{raw_store,partition_writer,manifest,query}.py
  realtime/{bar_builder,stream,run,reconcile}.py
  pipeline.py  factory.py  flows.py  reconcile.py  summary.py  benchmarks.py  cli.py
tests/  (fixtures: 6 real bhavcopy days, 1 PR bundle, 2 full-bhavdata files incl. a holiday stale copy, golden outputs)
reports/{quality_summary.md, daily/*.md, reconciliation.json, benchmarks.json, realtime/*.json}
```
