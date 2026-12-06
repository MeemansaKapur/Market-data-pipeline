"""Canonical schema for daily equity bars (silver layer). Every source parser must produce exactly this."""
from __future__ import annotations

import pyarrow as pa

KEY = ["symbol", "series"]

CANONICAL = pa.schema([
    ("symbol", pa.string()),
    ("series", pa.string()),
    ("isin", pa.string()),
    ("instrument_id", pa.int64()),
    ("name", pa.string()),
    ("open", pa.float64()),
    ("high", pa.float64()),
    ("low", pa.float64()),
    ("close", pa.float64()),
    ("last", pa.float64()),
    ("prev_close", pa.float64()),   # exchange's previous close, ADJUSTED by NSE for corporate actions
    ("settle", pa.float64()),
    ("volume", pa.int64()),
    ("turnover", pa.float64()),     # rupees
    ("trades", pa.int64()),
    ("lot_size", pa.int64()),
])

CANONICAL_COLUMNS = CANONICAL.names
PRICE_COLUMNS = ["open", "high", "low", "close", "last", "prev_close", "settle"]
