"""Measured numbers for the README. Every number here is produced by running this file."""
from __future__ import annotations

import io
import json
import os
import shutil
import statistics
import tempfile
import time
import zipfile
from pathlib import Path

import duckdb
import pandas as pd

from .config import Config
from .storage.query import MarketData


def _timeit(fn, repeat: int = 5) -> tuple[float, object]:
    times, out = [], None
    for _ in range(repeat):
        t0 = time.perf_counter()
        out = fn()
        times.append(time.perf_counter() - t0)
    return statistics.median(times), out


def _dir_size(p: Path, pattern: str) -> int:
    return sum(f.stat().st_size for f in p.glob(pattern))


def run_benchmarks(cfg: Config, repeat: int = 5) -> dict:
    root = cfg.data_root
    silver = root / "silver" / "equities"
    bench = root / "bench"
    csv_dir = bench / "csv"
    res: dict = {}

    # ---- storage: same clean data as CSV vs Parquet ------------------------------------------------
    if csv_dir.exists():
        shutil.rmtree(csv_dir)
    csv_dir.mkdir(parents=True)
    for part in sorted(silver.glob("trade_date=*/*.parquet")):
        d = part.parent.name.split("=")[1]
        df = pd.read_parquet(part)
        df.insert(0, "trade_date", d)
        df.to_csv(csv_dir / f"{d}.csv", index=False)
    raw_zip = _dir_size(root / "raw" / "nse_bhavcopy", "*/*.zip")
    raw_unzipped = 0
    for f in (root / "raw" / "nse_bhavcopy").glob("*/*.zip"):
        with zipfile.ZipFile(f) as zf:
            raw_unzipped += sum(i.file_size for i in zf.infolist())
    csv_b, pq_b = _dir_size(csv_dir, "*.csv"), _dir_size(silver, "trade_date=*/*.parquet")
    res["storage"] = {
        "partitions": len(list(silver.glob("trade_date=*"))),
        "raw_source_zip_mb": round(raw_zip / 1e6, 1), "raw_source_csv_unzipped_mb": round(raw_unzipped / 1e6, 1),
        "clean_csv_mb": round(csv_b / 1e6, 1), "clean_parquet_zstd_mb": round(pq_b / 1e6, 1),
        "csv_to_parquet_ratio": round(csv_b / pq_b, 1),
    }

    # what partition granularity costs: same rows compacted into one file per month
    monthly = bench / "monthly"
    if monthly.exists():
        shutil.rmtree(monthly)
    duckdb.sql(f"""COPY (SELECT *, strftime(trade_date, '%Y-%m') AS month FROM read_parquet('{(silver / "trade_date=*" / "*.parquet").as_posix()}',
                  hive_partitioning=true, hive_types={{'trade_date': DATE}})) TO '{monthly.as_posix()}'
                  (FORMAT parquet, COMPRESSION zstd, PARTITION_BY (month))""")
    res["storage"]["monthly_compacted_parquet_mb"] = round(_dir_size(monthly, "*/*.parquet") / 1e6, 1)
    res["storage"]["csv_to_monthly_parquet_ratio"] = round(csv_b / _dir_size(monthly, "*/*.parquet"), 1)

    # ---- query: 1 year of closes for all EQ symbols ----------------------------------------------------
    files = sorted(csv_dir.glob("*.csv"))
    raw_zips = sorted((root / "raw" / "nse_bhavcopy").glob("*/*.zip"))

    def pandas_raw_zips():
        # what a quant does without this pipeline: parse NSE's zipped UDiFF files directly
        df = pd.concat((pd.read_csv(f, usecols=["TradDt", "TckrSymb", "SctySrs", "ClsPric"]) for f in raw_zips), ignore_index=True)
        df = df[df["SctySrs"] == "EQ"]
        return df.pivot(index="TradDt", columns="TckrSymb", values="ClsPric")

    def pandas_csv():
        df = pd.concat((pd.read_csv(f, usecols=["trade_date", "symbol", "series", "close"]) for f in files), ignore_index=True)
        df = df[df["series"] == "EQ"]
        return df.pivot(index="trade_date", columns="symbol", values="close")

    md = MarketData(root)
    glob = (silver / "trade_date=*" / "*.parquet").as_posix()

    def duck_long():
        return md.con.execute(f"SELECT trade_date, symbol, close FROM read_parquet('{glob}', hive_partitioning=true) WHERE series='EQ'").df()

    def duck_matrix():
        return duck_long().pivot(index="trade_date", columns="symbol", values="close")

    def pandas_parquet():
        df = pd.read_parquet(silver, columns=["symbol", "series", "close"], filters=[("series", "==", "EQ")])
        return df

    t_pd, m_pd = _timeit(pandas_csv, max(2, repeat // 2))
    t_rz, m_rz = _timeit(pandas_raw_zips, max(2, repeat // 2))
    t_dl, long_df = _timeit(duck_long, repeat)
    t_dm, m_dm = _timeit(duck_matrix, repeat)
    t_pp, _ = _timeit(pandas_parquet, repeat)
    assert m_pd.shape == m_dm.shape == m_rz.shape, (m_pd.shape, m_dm.shape, m_rz.shape)
    res["query_1y_all_eq_closes"] = {
        "rows": int(len(long_df)), "matrix_shape": list(m_dm.shape),
        "pandas_parse_251_raw_nse_zips_s": round(t_rz, 3),
        "pandas_read_251_csvs_s": round(t_pd, 3), "pandas_read_parquet_s": round(t_pp, 3),
        "duckdb_parquet_long_s": round(t_dl, 3), "duckdb_parquet_to_matrix_s": round(t_dm, 3),
        "speedup_csv_pandas_vs_duckdb_matrix": round(t_pd / t_dm, 1),
        "speedup_raw_zips_vs_duckdb_matrix": round(t_rz / t_dm, 1),
    }

    # ---- partition pruning ----------------------------------------------------------------------------
    t_month, _ = _timeit(lambda: md.get_bars(None, "2026-11-01", "2026-11-30"), repeat)
    t_year, _ = _timeit(lambda: md.get_bars(None, "2025-12-01", "2026-12-04"), repeat)
    t_sym, one = _timeit(lambda: md.get_bars("RELIANCE", "2025-12-01", "2026-12-04"), repeat)
    plan = md.con.execute(f"EXPLAIN ANALYZE SELECT count(*) FROM read_parquet('{glob}', hive_partitioning=true, hive_types={{'trade_date': DATE}}) WHERE trade_date BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'").fetchall()
    plan_txt = "\n".join(r[1] for r in plan)
    files_scanned = None
    for line in plan_txt.splitlines():
        if "Files Read" in line:
            files_scanned = " ".join(line.strip("│ \n").split())
    res["partition_pruning"] = {"one_month_all_symbols_s": round(t_month, 4), "one_year_all_symbols_s": round(t_year, 4),
                                "one_symbol_one_year_s": round(t_sym, 4), "one_symbol_rows": int(len(one)),
                                "explain_files_line": files_scanned}

    # ---- end-to-end backfill from raw, no network (fresh data root, raw symlinked) ------------------------
    from .factory import build_ca_store, build_pipeline
    from .storage.raw_store import RawStore
    tmp = Path(tempfile.mkdtemp(prefix="mdp-bench-"))
    try:
        (tmp / "raw").symlink_to(root / "raw")
        bcfg = Config.load(cfg.root / "config" / "pipeline.yaml", **{"paths.data_root": str(tmp), "paths.reports": str(tmp / "reports")})

        class OfflineOnly:
            name = "nse_bhavcopy"
            def __init__(self): self.store = RawStore(tmp / "raw")
            def fetch(self, d):
                from .sources.base import NotPublished
                r = self.store.get(self.name, d)
                if r is None: raise NotPublished(str(d))
                return r

        pipe = build_pipeline(bcfg, source=OfflineOnly(), ca_store=build_ca_store(bcfg, offline=True))
        t0 = time.perf_counter()
        out = pipe.backfill(pd.Timestamp("2025-12-01").date(), pd.Timestamp("2026-12-04").date())
        total = time.perf_counter() - t0
        per_day = [r.seconds for r in out if r.status == "OK"]
        t1 = time.perf_counter()
        again = pipe.backfill(pd.Timestamp("2025-12-01").date(), pd.Timestamp("2026-12-04").date())
        noop = time.perf_counter() - t1
        res["backfill_from_raw"] = {"days": len(per_day), "rows": int(sum(r.rows_in for r in out)),
                                    "total_s": round(total, 1), "median_day_s": round(statistics.median(per_day), 3),
                                    "p95_day_s": round(sorted(per_day)[int(0.95 * len(per_day))], 3),
                                    "rerun_days_processed": len(again), "rerun_s": round(noop, 3)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    out = cfg.reports_dir / "benchmarks.json"
    out.write_text(json.dumps(res, indent=1))
    return res
