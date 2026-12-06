"""One-line access for quants: DuckDB SQL directly over the Parquet partitions, no server."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Iterable

import duckdb
import pandas as pd


class MarketData:
    def __init__(self, data_root: Path | str):
        self.root = Path(data_root)
        self.con = duckdb.connect()

    def _src(self, layer: str) -> str:
        path = {"silver": "silver/equities", "gold": "gold/equities", "quarantine": "silver/quarantine"}[layer]
        glob = (self.root / path / "trade_date=*" / "*.parquet").as_posix().replace("'", "''")
        return f"read_parquet('{glob}', hive_partitioning=true, hive_types={{'trade_date': DATE}})"

    def sql(self, query: str) -> pd.DataFrame:
        """Run SQL; use {silver}, {gold}, {quarantine} as table placeholders."""
        return self.con.execute(query.format(silver=self._src("silver"), gold=self._src("gold"),
                                             quarantine=self._src("quarantine"))).df()

    def get_bars(self, symbols: Iterable[str] | str | None = None, start: date | str | None = None,
                 end: date | str | None = None, *, adjusted: bool = False, series: Iterable[str] = ("EQ",),
                 columns: Iterable[str] | None = None) -> pd.DataFrame:
        """e.g. MarketData('data').get_bars('RELIANCE', '2026-01-01', '2026-06-30', adjusted=True)"""
        layer = "gold" if adjusted else "silver"
        default = (["open", "high", "low", "close", "volume", "adj_open", "adj_high", "adj_low",
                    "adj_close", "adj_volume", "adj_factor"] if adjusted
                   else ["open", "high", "low", "close", "volume", "turnover", "trades"])
        cols = ", ".join(["trade_date", "symbol", "series", *(columns or default)])
        where, params = [], []
        if start:
            where.append("trade_date >= ?"); params.append(pd.Timestamp(start).date())
        if end:
            where.append("trade_date <= ?"); params.append(pd.Timestamp(end).date())
        if series:
            series = list(series)
            where.append(f"series IN ({','.join('?' * len(series))})"); params += series
        if symbols is not None:
            symbols = [symbols] if isinstance(symbols, str) else list(symbols)
            where.append(f"symbol IN ({','.join('?' * len(symbols))})"); params += symbols
        q = f"SELECT {cols} FROM {self._src(layer)}"
        if where:
            q += " WHERE " + " AND ".join(where)
        q += " ORDER BY symbol, trade_date"
        return self.con.execute(q, params).df()

    def close_matrix(self, start: date | str, end: date | str, *, adjusted: bool = False) -> pd.DataFrame:
        """Dates x symbols matrix of (adjusted) closes for EQ series."""
        col = "adj_close" if adjusted else "close"
        df = self.get_bars(None, start, end, adjusted=adjusted, columns=[col])
        return df.pivot(index="trade_date", columns="symbol", values=col)
