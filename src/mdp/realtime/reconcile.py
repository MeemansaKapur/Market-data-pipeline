"""Reconcile our 1-minute bars (built from the trade stream) against the exchange's own 1-minute klines.
Uses one public REST request per symbol. The first and last minute of the run are partial and skipped."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import httpx
import pandas as pd

from .bar_builder import NS_PER_MIN

KLINES_URL = "https://api.binance.com/api/v3/klines"


def fetch_klines(symbol: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    r = httpx.get(KLINES_URL, params={"symbol": symbol, "interval": "1m", "startTime": start_ms, "endTime": end_ms, "limit": 1000}, timeout=20)
    r.raise_for_status()
    cols = ["open_time", "open", "high", "low", "close", "volume", "close_time", "qv", "trades", "tbv", "tqv", "ignore"]
    k = pd.DataFrame(r.json(), columns=cols)
    for c in ("open", "high", "low", "close", "volume"):
        k[c] = k[c].astype(float)
    k["minute_utc_ns"] = k["open_time"].astype("int64") * 1_000_000
    return k[["minute_utc_ns", "open", "high", "low", "close", "volume", "trades"]]


def reconcile_bars(data_root: Path, out: Path | None = None) -> dict:
    glob = (Path(data_root) / "realtime" / "bars_1m" / "*" / "*" / "*.parquet").as_posix()
    bars = duckdb.sql(f"SELECT * FROM read_parquet('{glob}')").df()
    results, detail = {}, []
    for sym, b in bars.groupby("symbol"):
        b = b.sort_values("minute_utc_ns").iloc[1:-1]            # drop partial first/last minute
        if b.empty:
            continue
        k = fetch_klines(sym, int(b.minute_utc_ns.min() // 1_000_000), int(b.minute_utc_ns.max() // 1_000_000))
        m = b.merge(k, on="minute_utc_ns", how="outer", suffixes=("", "_ex"), indicator=True)
        both = m[m["_merge"] == "both"]
        # exchange klines list minutes with zero trades too; we only build bars for minutes with trades
        missing_ours = m[(m["_merge"] == "right_only") & (m["trades_ex"] > 0)]
        ohlc_ok = (both[["open", "high", "low", "close"]].to_numpy() == both[["open_ex", "high_ex", "low_ex", "close_ex"]].to_numpy()).all(axis=1)
        vol_ok = (both["volume"] - both["volume_ex"]).abs() <= 1e-8 * both["volume_ex"].abs().clip(lower=1)
        trades_ok = both["trades"] == both["trades_ex"]
        results[sym] = {"minutes": int(len(both)), "minutes_missing_in_ours": int(len(missing_ours)),
                        "ohlc_match": int(ohlc_ok.sum()), "volume_match": int(vol_ok.sum()), "trade_count_match": int(trades_ok.sum())}
        detail += both.loc[~(ohlc_ok & vol_ok & trades_ok), ["symbol", "minute_utc_ns", "open", "open_ex", "close", "close_ex",
                                                               "volume", "volume_ex", "trades", "trades_ex"]].head(3).to_dict("records")
    tot = {k: sum(r[k] for r in results.values()) for k in ("minutes", "minutes_missing_in_ours", "ohlc_match", "volume_match", "trade_count_match")}
    summary = {"per_symbol": results, "total": tot, "mismatch_examples": detail}
    if out:
        Path(out).write_text(json.dumps(summary, indent=1, default=str))
    return summary


if __name__ == "__main__":
    import sys
    from ..config import Config
    cfg = Config.load()
    print(json.dumps(reconcile_bars(cfg.data_root, cfg.reports_dir / "realtime" / "bars_vs_exchange_klines.json"), indent=1, default=str))
