"""Reconciliation: our silver data (from the UDiFF bhavcopy) vs NSE's independently produced
sec_bhavdata_full file for the same day. Same idea as a parity service: two sources, one truth."""
from __future__ import annotations

import json
from datetime import date

import numpy as np
import pandas as pd

from .calendar import TradingCalendar
from .config import Config
from .sources.base import NotPublished, SchemaError
from .sources.factory import build_sources
from .sources.nse_bhavcopy import parse_full_bhavdata
from .storage.partition_writer import PartitionWriter


def reconcile_day(ours: pd.DataFrame, theirs: pd.DataFrame) -> dict:
    m = ours.merge(theirs, on=["symbol", "series"], how="outer", suffixes=("_ours", "_nse"), indicator=True)
    both = m[m["_merge"] == "both"]
    close_ok = np.round(both["close_ours"] * 100) == np.round(both["close_nse"] * 100)
    vol_ok = both["volume_ours"] == both["volume_nse"]
    trades_ok = both["trades_ours"] == both["trades_nse"]
    # sec_bhavdata_full publishes turnover in lakhs to 2 dp, so tolerance is half a unit: Rs 500
    turn_ok = (both["turnover_ours"] - both["turnover_nse"]).abs() <= 500 + 1e-6
    return {
        "rows_ours": int(len(ours)), "rows_nse": int(len(theirs)), "matched": int(len(both)),
        "only_ours": int((m["_merge"] == "left_only").sum()), "only_nse": int((m["_merge"] == "right_only").sum()),
        "only_ours_series": m.loc[m["_merge"] == "left_only", "series"].value_counts().head(5).to_dict(),
        "only_nse_series": m.loc[m["_merge"] == "right_only", "series"].value_counts().head(5).to_dict(),
        "close_mismatch": int((~close_ok).sum()), "volume_mismatch": int((~vol_ok).sum()),
        "trades_mismatch": int((~trades_ok).sum()), "turnover_mismatch": int((~turn_ok).sum()),
        "turnover_total_ours": float(both["turnover_ours"].sum()), "turnover_total_nse": float(both["turnover_nse"].sum()),
        "volume_total_ours": int(both["volume_ours"].sum()), "volume_total_nse": int(both["volume_nse"].sum()),
        "close_mismatch_sample": both.loc[~close_ok, ["symbol", "series", "close_ours", "close_nse"]].head(5).to_dict("records"),
    }


def reconcile_range(cfg: Config, start: date, end: date) -> dict:
    cal = TradingCalendar.from_yaml(cfg.path(cfg.section("calendar")["holidays_file"]))
    _, full, _ = build_sources(cfg)
    clean = PartitionWriter(cfg.data_root / "silver" / "equities")
    quar = PartitionWriter(cfg.data_root / "silver" / "quarantine")
    days, stale_files, missing = [], [], []
    # 1) holidays: does the 'full' source serve a file anyway? (it does: yesterday's, renamed)
    for d in sorted(set(cal.holidays) & {x for x in full.store.dates(full.name)}):
        if start <= d <= end:
            try:
                parse_full_bhavdata(full.fetch(d))
            except SchemaError as e:
                stale_files.append({"requested": d.isoformat(), "error": str(e)})
    # 2) trading days
    for d in cal.trading_days(start, end):
        if not clean.exists(d):
            continue
        try:
            theirs = parse_full_bhavdata(full.fetch(d))
        except (NotPublished, SchemaError) as e:
            missing.append({"date": d.isoformat(), "error": str(e)})
            continue
        ours = pd.concat([clean.read(d), quar.read(d) if quar.exists(d) else None], ignore_index=True)
        r = reconcile_day(ours[["symbol", "series", "close", "volume", "turnover", "trades"]], theirs)
        r["date"] = d.isoformat()
        days.append(r)
    df = pd.DataFrame(days)
    total = {
        "days_reconciled": len(df), "days_missing_reference": missing,
        "holiday_requests_served_stale_file": stale_files,
        "rows_matched": int(df["matched"].sum()), "rows_ours": int(df["rows_ours"].sum()), "rows_nse": int(df["rows_nse"].sum()),
        "only_ours": int(df["only_ours"].sum()), "only_nse": int(df["only_nse"].sum()),
        "close_mismatch": int(df["close_mismatch"].sum()), "volume_mismatch": int(df["volume_mismatch"].sum()),
        "trades_mismatch": int(df["trades_mismatch"].sum()), "turnover_mismatch": int(df["turnover_mismatch"].sum()),
        "days_fully_matching": int(((df["close_mismatch"] + df["volume_mismatch"] + df["trades_mismatch"] + df["turnover_mismatch"]) == 0).sum()),
        "turnover_total_ours_cr": round(df["turnover_total_ours"].sum() / 1e7, 2),
        "turnover_total_nse_cr": round(df["turnover_total_nse"].sum() / 1e7, 2),
        "worst_days": df.sort_values("close_mismatch", ascending=False).head(5)[["date", "close_mismatch", "volume_mismatch", "only_ours", "only_nse"]].to_dict("records"),
        "only_ours_series_example": df["only_ours_series"].iloc[-1] if len(df) else {},
        "only_nse_series_example": df["only_nse_series"].iloc[-1] if len(df) else {},
    }
    out = cfg.reports_dir / "reconciliation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": total, "days": days}, indent=1, default=str))
    return total
