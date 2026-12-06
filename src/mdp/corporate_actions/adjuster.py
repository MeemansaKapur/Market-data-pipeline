"""Gold layer: silver prices x cumulative adjustment factor.

Factors are stored, not just adjusted prices: when a new action arrives, gold is recomputed from silver +
factors in seconds. cumulative_factor(symbol, t) = product of price_factor for actions with ex_date > t.
The new gold version is written to gold/_versions/<id> and published by atomically swapping a symlink."""
from __future__ import annotations

import os
import shutil
import time
import uuid
from pathlib import Path

import duckdb
import pandas as pd


class Adjuster:
    def __init__(self, data_root: Path):
        self.root = Path(data_root)
        self.silver = self.root / "silver" / "equities"
        self.gold = self.root / "gold"

    def rebuild(self, factors: pd.DataFrame) -> dict:
        t0 = time.perf_counter()
        versions = self.gold / "_versions"
        versions.mkdir(parents=True, exist_ok=True)
        vid = f"{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
        out = versions / vid
        out.mkdir()
        factors_path = out / "factors.parquet"
        factors[["symbol", "ex_date", "action_type", "ratio", "price_factor", "source"]].to_parquet(factors_path, index=False)
        con = duckdb.connect()
        con.execute(f"CREATE VIEW silver AS SELECT * FROM read_parquet('{self.silver.as_posix()}/trade_date=*/*.parquet', hive_partitioning=true, hive_types={{'trade_date': DATE}})")
        con.execute(f"CREATE VIEW f AS SELECT symbol, CAST(ex_date AS DATE) ex_date, price_factor FROM read_parquet('{factors_path.as_posix()}')")
        con.execute(f"""
            COPY (
              WITH cum AS (
                SELECT s.trade_date, s.symbol, s.series, round(exp(sum(ln(f.price_factor))), 10) AS adj_factor
                FROM silver s JOIN f ON s.symbol = f.symbol AND f.ex_date > s.trade_date
                GROUP BY ALL),
              j AS (SELECT s.*, coalesce(c.adj_factor, 1.0) AS adj_factor
                    FROM silver s LEFT JOIN cum c USING (trade_date, symbol, series))
              SELECT *, open * adj_factor AS adj_open, high * adj_factor AS adj_high, low * adj_factor AS adj_low,
                     close * adj_factor AS adj_close, CAST(round(volume / adj_factor) AS BIGINT) AS adj_volume
              FROM j
            ) TO '{(out / 'equities').as_posix()}' (FORMAT parquet, COMPRESSION zstd, PARTITION_BY (trade_date))""")
        link = self.gold / "equities"
        tmp_link = self.gold / f".equities-{vid}"
        os.symlink(out / "equities", tmp_link)
        old = link.resolve().parent if link.is_symlink() else None
        os.replace(tmp_link, link)          # atomic publish: readers see the old or the new version, never a mix
        if old and old != out and old.exists():
            shutil.rmtree(old, ignore_errors=True)
        return {"version": vid, "factors": len(factors), "seconds": round(time.perf_counter() - t0, 2)}
