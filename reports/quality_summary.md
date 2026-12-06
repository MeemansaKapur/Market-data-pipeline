# Quality summary: NSE equities backfill

Range **2025-12-01 to 2026-12-04**: 251 trading days, 866,545 rows in, 5,515 symbols (3,041 in EQ series), 125 series. Quarantined 14 rows (0.0016%); kept with warnings 1,249 (0.144%). Equity-series rows (price rules apply): 795,290.

## Rule hit rates over the backfill

Row rules count rows; `missing_vs_prev_day` counts symbols; `row_count_drift` counts days.

| rule | flagged | pct_of_rows | days_with_hits |
|---|---|---|---|
| duplicate_key | 0 | 0 | 0 |
| positive_price | 0 | 0 | 0 |
| non_negative_volume | 0 | 0 | 0 |
| ohlc_consistency | 14 | 0.002 | 13 |
| on_tick_grid | 755 | 0.087 | 148 |
| price_jump | 78 | 0.009 | 58 |
| stale_price | 416 | 0.048 | 176 |
| missing_vs_prev_day | 4,351 | 0.502 | 246 |
| row_count_drift | 0 | 0 | 0 |

## Most-flagged symbols per WARN rule

| rule | symbol | days |
|---|---|---|
| on_tick_grid | CERA | 21 |
| on_tick_grid | WIPRO | 21 |
| on_tick_grid | MWL | 21 |
| price_jump | GICL | 2 |
| price_jump | DAVANGERE | 2 |
| price_jump | ZAGGLE | 2 |
| stale_price | FILATFASH | 81 |
| stale_price | SANWARIA | 53 |
| stale_price | DHARAN | 51 |

## Quarantined rows

| trade_date | symbol | series | open | high | low | close | volume | reasons |
|---|---|---|---|---|---|---|---|---|
| 2025-12-03 | IDEA | T0 | 10.39 | 10.39 | 10.39 | 10.55 | 2 | ohlc_consistency |
| 2025-12-04 | ONGC | T0 | 240.1 | 240.1 | 240.1 | 242.2 | 1 | ohlc_consistency |
| 2025-12-05 | ONGC | T0 | 242.2 | 242.2 | 242.2 | 241.2 | 1 | ohlc_consistency |
| 2025-12-23 | TATASTEEL | T0 | 170 | 170 | 170 | 170.9 | 1 | ohlc_consistency |
| 2025-12-23 | IDEA | T0 | 12 | 12 | 12 | 12.01 | 1 | ohlc_consistency |
| 2025-12-24 | IDEA | T0 | 12 | 12 | 12 | 12.02 | 1 | ohlc_consistency |
| 2026-02-23 | IDEA | T0 | 11.27 | 11.27 | 11.27 | 10.98 | 1 | ohlc_consistency |
| 2026-02-24 | IDEA | T0 | 10.98 | 10.98 | 10.98 | 10.91 | 1 | ohlc_consistency |
| 2026-03-05 | IDEA | T0 | 9.88 | 9.88 | 9.88 | 10.22 | 1 | ohlc_consistency |
| 2026-03-23 | NHPC | T0 | 75 | 75 | 75 | 75.28 | 1 | ohlc_consistency |
| 2026-04-02 | YESBANK | T0 | 17.26 | 17.26 | 17.26 | 17.87 | 1 | ohlc_consistency |
| 2026-04-09 | MAHABANK | T0 | 70 | 70 | 70 | 70.03 | 1 | ohlc_consistency |
| 2026-04-23 | RELIANCE | T0 | 1,346 | 1,346 | 1,346 | 1,343 | 1 | ohlc_consistency |
| 2026-09-16 | IIFL | T0 | 575 | 579 | 575 | 585.7 | 5,000 | ohlc_consistency |

## Corporate actions (NSE bc file)

| action_type | status | count |
|---|---|---|
| debt_service | active | 4,180 |
| dividend | active | 1,844 |
| debt_service | superseded | 207 |
| distribution | active | 101 |
| split | active | 64 |
| rights | active | 57 |
| bonus | active | 52 |
| buyback | active | 42 |
| dividend | superseded | 17 |
| demerger | active | 12 |
| call_money | superseded | 10 |
| merger | superseded | 6 |
| capital_reduction | superseded | 5 |
| other | active | 3 |
| demerger | superseded | 2 |
| distribution | superseded | 1 |
| call_money | active | 1 |
| split | superseded | 1 |


110 (symbol, ex-date) adjustment events from split/bonus/consolidation actions in range; 110 have prices on both sides; **110 confirmed by price** (close move within 25% of the official factor). Overnight 'crashes' below -30% on ex-dates: **102 unadjusted vs 0 adjusted**.

| symbol | ex_date | action_type | ratio | price_factor | raw_return_ratio | adj_return_ratio | implied_vs_official |
|---|---|---|---|---|---|---|---|
| CAMS | 2025-12-05 | split | FV 10->2 | 0.2 | 0.196 | 0.9802 | 0.9802 |
| INM | 2025-12-05 | bonus | 1:1 | 0.5 | 0.5276 | 1.055 | 1.055 |
| SIKKO | 2025-12-08 | bonus | 1:1 | 0.5 | 0.5245 | 1.049 | 1.049 |
| BHARATRAS | 2025-12-12 | bonus+split | 1:1 & FV 10->5 | 0.25 | 0.2684 | 1.073 | 1.073 |
| BECTORFOOD | 2025-12-12 | split | FV 10->2 | 0.2 | 0.207 | 1.035 | 1.035 |
| MONEYBOXX | 2025-12-15 | bonus | 1:1 | 0.5 | 0.5019 | 1.004 | 1.004 |
| LALPATHLAB | 2025-12-19 | bonus | 1:1 | 0.5 | 0.4981 | 0.9963 | 0.9963 |
| KMEW | 2025-12-22 | split | FV 10->5 | 0.5 | 0.547 | 5.47 | 1.094 |
| GRMOVER | 2025-12-24 | bonus | 2:1 | 0.3333 | 0.3277 | 0.983 | 0.983 |
| RAMRAT | 2025-12-26 | bonus | 1:1 | 0.5 | 0.5022 | 1.004 | 1.004 |
| NUVAMA | 2025-12-26 | split | FV 10->2 | 0.2 | 0.1961 | 0.9806 | 0.9806 |
| MCX | 2026-01-02 | split | FV 10->2 | 0.2 | 0.2017 | 1.008 | 1.008 |
| ORIENTTECH | 2026-01-05 | bonus | 1:10 | 0.9091 | 0.985 | 1.083 | 1.083 |
| SKMEGGPROD | 2026-01-12 | split | FV 10->5 | 0.5 | 0.4648 | 0.9295 | 0.9295 |
| AIIL | 2026-01-13 | bonus | 4:1 | 0.2 | 0.2155 | 1.078 | 1.078 |
| KOTAKBANK | 2026-01-14 | split | FV 5->1 | 0.2 | 0.1974 | 0.9871 | 0.9871 |
| AJMERA | 2026-01-14 | split | FV 10->2 | 0.2 | 0.2033 | 1.017 | 1.017 |
| BESTAGRO | 2026-01-16 | bonus+split | 1:2 & FV 10->1 | 0.0667 | 0.0683 | 1.024 | 1.024 |
| GROWWSLVR | 2026-02-06 | split | FV 10->1 | 0.1 | 0.0949 | 0.9493 | 0.9493 |
| GROWWGOLD | 2026-02-06 | split | FV 10->1 | 0.1 | 0.0989 | 0.9892 | 0.9892 |
| DHARIWAL | 2026-02-06 | split | FV 10->2 | 0.2 | 0.2039 | 1.019 | 1.019 |
| QNIFTY | 2026-02-13 | split | FV 10->1 | 0.1 | 0.0989 | 0.9888 | 0.9888 |
| DELPHIFX | 2026-02-13 | bonus+split | 2:1 & FV 10->2 | 0.0667 | 0.0732 | 1.098 | 1.098 |
| AXITA | 2026-02-13 | bonus | 1:10 | 0.9091 | 0.9348 | 1.028 | 1.028 |
| ANGELONE | 2026-02-26 | split | FV 10->1 | 0.1 | 0.099 | 0.99 | 0.99 |
| SILVER1 | 2026-02-27 | split | FV 10->1 | 0.1 | 0.1032 | 1.032 | 1.032 |
| INFOBEAN | 2026-02-27 | bonus | 3:1 | 0.25 | 0.2579 | 1.032 | 1.032 |
| MIDCAP | 2026-02-27 | split | FV 10->1 | 0.1 | 0.0992 | 0.9918 | 0.9918 |
| CONS | 2026-02-27 | split | FV 10->1 | 0.1 | 0.0989 | 0.9887 | 0.9887 |
| BANKNIFTY1 | 2026-02-27 | split | FV 10->1 | 0.1 | 0.0991 | 0.9906 | 0.9906 |
| NV20 | 2026-02-27 | split | FV 10->1 | 0.1 | 0.0992 | 0.9925 | 0.9925 |
| VGL | 2026-03-02 | split | FV 10->5 | 0.5 | 0.5388 | 2.694 | 1.078 |
| FOCE | 2026-03-02 | bonus | 7:5 | 0.4167 | 0.3959 | 0.95 | 0.95 |
| AQYLON | 2026-03-05 | split | FV 10->1 | 0.1 | 0.105 | 1.05 | 1.05 |
| LICMFGOLD | 2026-03-06 | split | FV 100->1 | 0.01 | 0.0099 | 0.9943 | 0.9943 |
| SILVERTUC | 2026-03-06 | bonus+split | 1:1 & FV 10->2 | 0.1 | 0.105 | 1.05 | 1.05 |
| KAPSTON | 2026-03-06 | bonus | 1:2 | 0.6667 | 0.6999 | 5.25 | 1.05 |
| CUPID | 2026-03-09 | bonus | 4:1 | 0.2 | 0.2277 | 1.139 | 1.139 |
| ECLERX | 2026-03-13 | bonus | 1:1 | 0.5 | 0.5002 | 1 | 1 |
| METROPOLIS | 2026-03-20 | bonus | 3:1 | 0.25 | 0.2419 | 0.9674 | 0.9674 |
| KILITCH | 2026-03-24 | bonus | 1:1 | 0.5 | 0.4869 | 0.9739 | 0.9739 |
| V2RETAIL | 2026-03-25 | split | FV 10->1 | 0.1 | 0.1019 | 1.019 | 1.019 |
| HIRECT | 2026-03-27 | bonus | 1:1 | 0.5 | 0.4518 | 0.9035 | 0.9035 |
| IRB | 2026-03-30 | bonus | 1:1 | 0.5 | 0.5409 | 1.082 | 1.082 |
| RNBDENIMS | 2026-04-02 | bonus+split | 1:2 & FV 2->1 | 0.3333 | 0.3166 | 0.9499 | 0.9499 |
| RMDRIP | 2026-04-10 | bonus | 5:7 | 0.5833 | 0.5938 | 1.018 | 1.018 |
| PASHUPATI | 2026-04-17 | split | FV 10->1 | 0.1 | 0.099 | 2.476 | 0.9902 |
| AHCL | 2026-04-24 | bonus+split | 1:1 & FV 10->2 | 0.1 | 0.1104 | 1.104 | 1.104 |
| IVZINGOLD | 2026-04-30 | split | FV 100->1 | 0.01 | 0.0102 | 1.019 | 1.019 |
| AVROIND | 2026-05-05 | split | FV 10->1 | 0.1 | 0.0947 | 0.9473 | 0.9473 |
| LICI | 2026-05-29 | bonus | 1:1 | 0.5 | 0.4956 | 0.9912 | 0.9912 |
| LEMERITE | 2026-05-29 | split | FV 10->2 | 0.2 | 0.19 | 0.9501 | 0.9501 |
| ANANDRATHI | 2026-06-03 | bonus | 1:1 | 0.5 | 0.5044 | 1.009 | 1.009 |
| TRENT | 2026-06-04 | bonus | 1:2 | 0.6667 | 0.6665 | 0.9997 | 0.9997 |
| E2E | 2026-06-05 | split | FV 10->1 | 0.1 | 0.105 | 1.05 | 1.05 |
| CUB | 2026-06-12 | bonus | 1:3 | 0.75 | 0.7854 | 1.047 | 1.047 |
| BRIGADE | 2026-06-17 | bonus | 1:3 | 0.75 | 0.7856 | 1.048 | 1.048 |
| DBEIL | 2026-06-19 | split | FV 10->1 | 0.1 | 0.1048 | 1.048 | 1.048 |
| ZFCVINDIA | 2026-06-24 | bonus | 5:1 | 0.1667 | 0.1654 | 0.9922 | 0.9922 |
| KOTYARK | 2026-06-24 | bonus | 10:1 | 0.0909 | 0.0954 | 1.05 | 1.05 |
| DIVINEHIRA | 2026-07-02 | bonus | 2:1 | 0.3333 | 0.3396 | 1.019 | 1.019 |
| HEALTHADD | 2026-07-03 | split | FV 10->1 | 0.1 | 0.1026 | 1.026 | 1.026 |
| KRISHANA | 2026-07-03 | split | FV 10->2 | 0.2 | 0.2128 | 1.064 | 1.064 |
| MBAPL | 2026-07-03 | split | FV 10->2 | 0.2 | 0.2071 | 1.036 | 1.036 |
| MIDQ50ADD | 2026-07-03 | split | FV 10->1 | 0.1 | 0.0998 | 0.9984 | 0.9984 |
| VMARCIND | 2026-07-07 | bonus | 5:1 | 0.1667 | 0.1848 | 1.109 | 1.109 |
| GOLDIAM | 2026-07-10 | bonus | 1:3 | 0.75 | 0.8989 | 1.199 | 1.199 |
| PSUBANK | 2026-07-10 | split | FV 10->1 | 0.1 | 0.1037 | 1.037 | 1.037 |
| MWL | 2026-07-10 | split | FV 10->1 | 0.1 | 0.099 | 0.9899 | 0.9899 |
| POCL | 2026-07-21 | split | FV 5->2 | 0.4 | 0.4003 | 1.001 | 1.001 |
| JLHL | 2026-07-24 | split | FV 10->2 | 0.2 | 0.2053 | 1.026 | 1.026 |
| PSRAJ | 2026-07-24 | split | FV 10->2 | 0.2 | 0.21 | 1.05 | 1.05 |
| HARDWYN | 2026-07-28 | bonus | 2:5 | 0.7143 | 0.737 | 1.032 | 1.032 |
| IVZINNIFTY | 2026-07-31 | split | FV 10->1 | 0.1 | 0.1007 | 1.007 | 1.007 |
| SAHANA | 2026-07-31 | bonus | 1:5 | 0.8333 | 0.898 | 1.078 | 1.078 |
| NARMADA | 2026-07-31 | split | FV 10->5 | 0.5 | 0.4703 | 0.9406 | 0.9406 |
| TEMBO | 2026-08-05 | split | FV 10->1 | 0.1 | 0.1148 | 1.148 | 1.148 |
| KIRLPNU | 2026-08-18 | split | FV 2->1 | 0.5 | 0.4955 | 0.9909 | 0.9909 |
| GOODLUCK | 2026-08-21 | bonus | 2:1 | 0.3333 | 0.341 | 1.023 | 1.023 |
| TDPOWERSYS | 2026-08-24 | split | FV 2->1 | 0.5 | 0.5083 | 1.016 | 1.016 |
| AILIMITED | 2026-08-24 | bonus | 1:1 | 0.5 | 0.5245 | 1.049 | 1.049 |
| CORDELIA | 2026-08-25 | split | FV 10->1 | 0.1 | 0.1001 | 1.001 | 1.001 |
| SILVERADD | 2026-08-28 | split | FV 10->1 | 0.1 | 0.1016 | 1.016 | 1.016 |
| GOLDADD | 2026-08-28 | split | FV 10->1 | 0.1 | 0.1004 | 1.004 | 1.004 |
| TCC | 2026-09-04 | split | FV 10->2 | 0.2 | 0.1892 | 0.9458 | 0.9458 |
| PGIL | 2026-09-11 | bonus | 1:1 | 0.5 | 0.4994 | 0.9987 | 0.9987 |
| IDEALTECHO | 2026-09-11 | bonus | 1:1 | 0.5 | 0.5784 | 1.157 | 1.157 |
| ORIANA | 2026-09-18 | split | FV 10->2 | 0.2 | 0.2015 | 1.007 | 1.007 |
| TAALTECH | 2026-09-22 | split | FV 10->2 | 0.2 | 0.2074 | 1.037 | 1.037 |
| CHAVDA | 2026-09-24 | bonus | 1:1 | 0.5 | 0.5021 | 1.004 | 1.004 |
| AASTHA | 2026-09-28 | bonus | 1:1 | 0.5 | 0.5404 | 1.081 | 1.081 |
| ARIHANTACA | 2026-10-01 | bonus | 1:1 | 0.5 | 0.4466 | 0.8932 | 0.8932 |
| BLSE | 2026-10-06 | split | FV 10->5 | 0.5 | 0.5042 | 1.008 | 1.008 |
| BUILDPRO | 2026-10-08 | split | FV 10->2 | 0.2 | 0.1922 | 0.9608 | 0.9608 |
| MOLDTKPAC | 2026-10-09 | bonus | 1:1 | 0.5 | 0.5005 | 1.001 | 1.001 |
| MOLDTECH | 2026-10-09 | bonus | 1:1 | 0.5 | 0.525 | 1.05 | 1.05 |
| AISL | 2026-10-09 | bonus | 1:1 | 0.5 | 0.4755 | 0.951 | 0.951 |
| OLIL | 2026-10-15 | bonus | 1:2 | 0.6667 | 0.6752 | 1.013 | 1.013 |
| BANSALWIRE | 2026-10-16 | split | FV 5->1 | 0.2 | 0.1953 | 0.9767 | 0.9767 |
| JSWDULUX | 2026-10-22 | split | FV 10->1 | 0.1 | 0.1009 | 1.009 | 1.009 |
| AZADIND | 2026-10-23 | split | FV 10->2 | 0.2 | 0.188 | 0.9402 | 0.9402 |
| ANLON | 2026-11-02 | bonus | 2:5 | 0.7143 | 0.7792 | 1.091 | 1.091 |
| CONCORDBIO | 2026-11-04 | bonus | 1:1 | 0.5 | 0.5338 | 1.068 | 1.068 |
| GNRL | 2026-11-05 | split | FV 10->1 | 0.1 | 0.1149 | 1.149 | 1.149 |
| KMEW | 2026-11-06 | split | FV 5->1 | 0.2 | 0.2077 | 1.038 | 1.038 |
| PASHUPATI | 2026-11-13 | bonus | 3:2 | 0.4 | 0.4194 | 1.048 | 1.048 |
| BNAGROCHEM | 2026-11-16 | split | FV 10->1 | 0.1 | 0.105 | 1.05 | 1.05 |
| VGL | 2026-11-27 | split | FV 5->2 | 0.4 | 0.399 | 0.9974 | 0.9974 |
| INTERARCH | 2026-11-30 | split | FV 10->2 | 0.2 | 0.2002 | 1.001 | 1.001 |
| TECHM | 2026-11-30 | bonus | 1:1 | 0.5 | 0.524 | 1.048 | 1.048 |

## Calendar check

```json
{
 "range": "2025-12-01..2026-12-04",
 "weekdays": 265,
 "calendar_trading_days": 251,
 "files_published": 251,
 "holidays_in_range": 16,
 "holidays_confirmed_not_published": 16,
 "holiday_but_file_published": [],
 "trading_day_but_not_published": [],
 "special_sessions_published": [
  "2026-02-01",
  "2026-11-08"
 ],
 "weekday_not_published_and_not_in_holiday_list": []
}
```

## Reconciliation vs sec_bhavdata_full

```json
{
 "days_reconciled": 251,
 "days_missing_reference": [],
 "holiday_requests_served_stale_file": [
  {
   "requested": "2025-12-25",
   "error": "file contains dates ['2025-12-24'] but was requested for 2025-12-25"
  },
  {
   "requested": "2026-01-15",
   "error": "file contains dates ['2026-01-14'] but was requested for 2026-01-15"
  },
  {
   "requested": "2026-01-26",
   "error": "file contains dates ['2026-01-23'] but was requested for 2026-01-26"
  },
  {
   "requested": "2026-03-03",
   "error": "file contains dates ['2026-03-02'] but was requested for 2026-03-03"
  },
  {
   "requested": "2026-03-26",
   "error": "file contains dates ['2026-03-25'] but was requested for 2026-03-26"
  },
  {
   "requested": "2026-03-31",
   "error": "file contains dates ['2026-03-30'] but was requested for 2026-03-31"
  },
  {
   "requested": "2026-04-03",
   "error": "file contains dates ['2026-04-02'] but was requested for 2026-04-03"
  },
  {
   "requested": "2026-04-14",
   "error": "file contains dates ['2026-04-13'] but was requested for 2026-04-14"
  },
  {
   "requested": "2026-05-01",
   "error": "file contains dates ['2026-04-30'] but was requested for 2026-05-01"
  },
  {
   "requested": "2026-05-28",
   "error": "file contains dates ['2026-05-27'] but was requested for 2026-05-28"
  },
  {
   "requested": "2026-06-26",
   "error": "file contains dates ['2026-06-25'] but was requested for 2026-06-26"
  },
  {
   "requested": "2026-09-14",
   "error": "file contains dates ['2026-09-11'] but was requested for 2026-09-14"
  },
  {
   "requested": "2026-10-02",
   "error": "file contains dates ['2026-10-01'] but was requested for 2026-10-02"
  },
  {
   "requested": "2026-10-20",
   "error": "file contains dates ['2026-10-19'] but was requested for 2026-10-20"
  },
  {
   "requested": "2026-11-10",
   "error": "file contains dates ['2026-11-09'] but was requested for 2026-11-10"
  },
  {
   "requested": "2026-11-24",
   "error": "file contains dates ['2026-11-23'] but was requested for 2026-11-24"
  }
 ],
 "rows_matched": 824870,
 "rows_ours": 866545,
 "rows_nse": 824870,
 "only_ours": 41675,
 "only_nse": 0,
 "close_mismatch": 0,
 "volume_mismatch": 0,
 "trades_mismatch": 0,
 "turnover_mismatch": 0,
 "days_fully_matching": 251,
 "turnover_total_ours_cr": 30273000.16,
 "turnover_total_nse_cr": 30273000.4,
 "worst_days": [
  {
   "date": "2025-12-01",
   "close_mismatch": 0,
   "volume_mismatch": 0,
   "only_ours": 142,
   "only_nse": 0
  },
  {
   "date": "2026-08-12",
   "close_mismatch": 0,
   "volume_mismatch": 0,
   "only_ours": 172,
   "only_nse": 0
  },
  {
   "date": "2026-07-24",
   "close_mismatch": 0,
   "volume_mismatch": 0,
   "only_ours": 173,
   "only_nse": 0
  },
  {
   "date": "2026-07-27",
   "close_mismatch": 0,
   "volume_mismatch": 0,
   "only_ours": 160,
   "only_nse": 0
  },
  {
   "date": "2026-07-28",
   "close_mismatch": 0,
   "volume_mismatch": 0,
   "only_ours": 142,
   "only_nse": 0
  }
 ],
 "only_ours_series_example": {
  "N0": 27,
  "SG": 26,
  "TB": 11,
  "N1": 8,
  "N6": 8
 },
 "only_nse_series_example": {}
}
```

## Benchmarks

```json
{
 "storage": {
  "partitions": 251,
  "raw_source_zip_mb": 48.6,
  "raw_source_csv_unzipped_mb": 149.4,
  "clean_csv_mb": 114.8,
  "clean_parquet_zstd_mb": 68.2,
  "csv_to_parquet_ratio": 1.7,
  "monthly_compacted_parquet_mb": 33.2,
  "csv_to_monthly_parquet_ratio": 3.5
 },
 "query_1y_all_eq_closes": {
  "rows": 627830,
  "matrix_shape": [
   251,
   3041
  ],
  "pandas_parse_251_raw_nse_zips_s": 0.461,
  "pandas_read_251_csvs_s": 0.215,
  "pandas_read_parquet_s": 0.038,
  "duckdb_parquet_long_s": 0.052,
  "duckdb_parquet_to_matrix_s": 0.091,
  "speedup_csv_pandas_vs_duckdb_matrix": 2.4,
  "speedup_raw_zips_vs_duckdb_matrix": 5.0
 },
 "partition_pruning": {
  "one_month_all_symbols_s": 0.0173,
  "one_year_all_symbols_s": 0.1117,
  "one_symbol_one_year_s": 0.0297,
  "one_symbol_rows": 251,
  "explain_files_line": "Total Files Read: 20"
 },
 "backfill_from_raw": {
  "days": 251,
  "rows": 866545,
  "total_s": 42.5,
  "median_day_s": 0.163,
  "p95_day_s": 0.215,
  "rerun_days_processed": 0,
  "rerun_s": 0.006
 }
}
```

## Real-time stream (latest run)

```json
{
 "elapsed_s": 3609.6,
 "messages": 269900,
 "trades": 269900,
 "avg_msgs_per_s": 74.8,
 "peak_msgs_per_s": 2037,
 "dropped_queue_full": 0,
 "max_queue_depth": 892,
 "reconnects": 0,
 "disconnect_gaps_s": [],
 "rows_written": 269900,
 "bars_written": 362,
 "files_written": 437,
 "late_trades": 0,
 "duplicates": 0,
 "out_of_order": 0,
 "time_gaps_count": 0,
 "time_gaps_max_s": 0,
 "completeness": {
  "BTCUSDT": {
   "received": 130133,
   "expected_by_id": 130133,
   "missing": 0
  },
  "ETHUSDT": {
   "received": 66981,
   "expected_by_id": 66981,
   "missing": 0
  },
  "BNBUSDT": {
   "received": 20006,
   "expected_by_id": 20006,
   "missing": 0
  },
  "SOLUSDT": {
   "received": 19648,
   "expected_by_id": 19648,
   "missing": 0
  },
  "DOGEUSDT": {
   "received": 14389,
   "expected_by_id": 14389,
   "missing": 0
  },
  "XRPUSDT": {
   "received": 18743,
   "expected_by_id": 18743,
   "missing": 0
  }
 },
 "lag": {
  "n": 269900,
  "p50_ms": 43.220001220703125,
  "p90_ms": 117.23430099487307,
  "p99_ms": 246.84208526611337,
  "p999_ms": 334.24281585693404,
  "max_ms": 483.718994140625,
  "min_ms": 26.333999633789062
 },
 "started_utc": "2026-12-06T19:34:57.982885+00:00",
 "symbols": [
  "btcusdt",
  "ethusdt",
  "solusdt",
  "bnbusdt",
  "xrpusdt",
  "dogeusdt"
 ]
}
```
