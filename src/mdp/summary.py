"""Backfill-level quality summary (reports/quality_summary.md): rule hit rates, corporate actions,
calendar check, reconciliation, benchmarks, real-time stream. Built only from stored data."""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta

import pandas as pd

from .calendar import TradingCalendar
from .config import Config
from .storage.manifest import Manifest
from .storage.query import MarketData
from .storage.raw_store import RawStore


def calendar_check(cfg: Config, start: date, end: date) -> dict:
    """Is the holiday file consistent with what NSE actually published?"""
    cal = TradingCalendar.from_yaml(cfg.path(cfg.section("calendar")["holidays_file"]))
    raw = RawStore(cfg.data_root / "raw")
    published = {d for d in raw.dates("nse_bhavcopy") if start <= d <= end}
    not_pub = set()
    p = cfg.data_root / "raw" / "nse_bhavcopy" / "_not_published"
    if p.exists():
        not_pub = {date.fromisoformat(f"{f.stem[:4]}-{f.stem[4:6]}-{f.stem[6:]}") for f in p.glob("*.json")}
    days = [start + timedelta(n) for n in range((end - start).days + 1)]
    weekdays = [d for d in days if d.weekday() < 5]
    hol = [d for d in weekdays if d in cal.holidays]
    return {
        "range": f"{start}..{end}", "weekdays": len(weekdays), "calendar_trading_days": len(cal.trading_days(start, end)),
        "files_published": len(published), "holidays_in_range": len(hol),
        "holidays_confirmed_not_published": sum(d in not_pub for d in hol),
        "holiday_but_file_published": sorted(str(d) for d in hol if d in published),
        "trading_day_but_not_published": sorted(str(d) for d in cal.trading_days(start, end) if d not in published),
        "special_sessions_published": sorted(str(d) for d in cal.special_sessions if start <= d <= end and d in published),
        "weekday_not_published_and_not_in_holiday_list": sorted(str(d) for d in not_pub if start <= d <= end and d.weekday() < 5 and d not in cal.holidays),
    }


def _md_table(df: pd.DataFrame) -> str:
    if df.empty:
        return "_none_\n"
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for r in df.itertuples(index=False):
        lines.append("| " + " | ".join(f"{v:,.4g}" if isinstance(v, float) else f"{v:,}" if isinstance(v, int) else str(v) for v in r) + " |")
    return "\n".join(lines) + "\n"


def write_summary(cfg: Config) -> str:
    md = MarketData(cfg.data_root)
    man = Manifest(cfg.data_root / "manifest.json")
    ok = [e for e in man.entries() if e.status == "OK"]
    start, end = date.fromisoformat(ok[0].trade_date), date.fromisoformat(ok[-1].trade_date)
    rows_in = sum(e.rows_in for e in ok)
    rule_totals: Counter = Counter()
    days_hit: Counter = Counter()
    for e in ok:
        for k, v in e.rule_counts.items():
            rule_totals[k] += v
            days_hit[k] += v > 0
    cov = md.sql("SELECT count(*) n, count(DISTINCT symbol) syms, count(DISTINCT symbol) FILTER (WHERE series='EQ') eq_syms, count(DISTINCT series) n_series FROM {silver}").iloc[0]
    eq_rows = int(md.sql("SELECT count(*) FROM {silver} WHERE series IN ('EQ','BE','BZ','SM','ST')").iloc[0, 0])
    rules = pd.DataFrame([{"rule": k, "flagged": int(v), "pct_of_rows": round(100 * v / rows_in, 3), "days_with_hits": int(days_hit[k])}
                          for k, v in rule_totals.items()])
    top = md.sql("""SELECT flag AS rule, symbol, count(*) AS days FROM (SELECT symbol, unnest(string_split(warn_flags, ';')) flag
                    FROM {silver} WHERE warn_flags <> '') GROUP BY flag, symbol QUALIFY row_number() OVER (PARTITION BY flag ORDER BY count(*) DESC) <= 3
                    ORDER BY rule, days DESC""")
    quarantine = md.sql("SELECT CAST(trade_date AS VARCHAR) AS trade_date, symbol, series, open, high, low, close, volume, reasons FROM {quarantine} ORDER BY trade_date")
    ca_path = cfg.data_root / "silver" / "reference" / "corporate_actions.parquet"
    ca = pd.read_parquet(ca_path) if ca_path.exists() else pd.DataFrame()
    parts = [
        "# Quality summary: NSE equities backfill\n",
        f"Range **{start} to {end}**: {len(ok)} trading days, {rows_in:,} rows in, {int(cov.syms):,} symbols "
        f"({int(cov.eq_syms):,} in EQ series), {int(cov.n_series)} series. "
        f"Quarantined {sum(e.rows_quarantined for e in ok):,} rows ({sum(e.rows_quarantined for e in ok) / rows_in:.4%}); "
        f"kept with warnings {sum(e.rows_warned for e in ok):,} ({sum(e.rows_warned for e in ok) / rows_in:.3%}). "
        f"Equity-series rows (price rules apply): {eq_rows:,}.\n",
        "## Rule hit rates over the backfill\n",
        "Row rules count rows; `missing_vs_prev_day` counts symbols; `row_count_drift` counts days.\n",
        _md_table(rules),
        "## Most-flagged symbols per WARN rule\n", _md_table(top),
        "## Quarantined rows\n", _md_table(quarantine.head(30)),
    ]
    if len(ca):
        in_range = ca[(ca["ex_date"] >= start) & (ca["ex_date"] <= end)]
        parts += ["## Corporate actions (NSE bc file)\n",
                  _md_table(in_range.groupby(["action_type", "status"]).size().reset_index(name="count").sort_values("count", ascending=False))]
        from .factory import build_ca_store
        store = build_ca_store(cfg, offline=True)
        store.refresh_from_raw()
        f = store.factors()
        f = f[(f["ex_date"] >= start) & (f["ex_date"] <= end)]
        if len(f):
            con = md.con
            con.register("f", f[["symbol", "ex_date", "action_type", "ratio", "price_factor"]])
            chk = md.sql("""
                WITH s AS (SELECT symbol, trade_date, close, adj_close FROM {gold} WHERE series IN ('EQ','BE','BZ','SM','ST')),
                x AS (SELECT f.symbol, f.ex_date, f.action_type, f.ratio, f.price_factor,
                       (SELECT close FROM s WHERE s.symbol=f.symbol AND s.trade_date >= f.ex_date ORDER BY trade_date LIMIT 1) AS close_on,
                       (SELECT close FROM s WHERE s.symbol=f.symbol AND s.trade_date <  f.ex_date ORDER BY trade_date DESC LIMIT 1) AS close_before,
                       (SELECT adj_close FROM s WHERE s.symbol=f.symbol AND s.trade_date <  f.ex_date ORDER BY trade_date DESC LIMIT 1) AS adj_close_before
                      FROM f)
                SELECT *, close_on/close_before AS raw_return_ratio, close_on/adj_close_before AS adj_return_ratio FROM x ORDER BY ex_date""")
            chk["implied_vs_official"] = chk["raw_return_ratio"] / chk["price_factor"]
            confirmed = ((chk["implied_vs_official"] - 1).abs() <= 0.25).sum()
            traded = chk["close_on"].notna() & chk["close_before"].notna()
            fake_crash_raw = (chk["raw_return_ratio"] < 0.7).sum()
            fake_crash_adj = (chk["adj_return_ratio"] < 0.7).sum()
            parts += [f"\n{len(f)} (symbol, ex-date) adjustment events from split/bonus/consolidation actions in range; {int(traded.sum())} have prices on both sides; "
                      f"**{int(confirmed)} confirmed by price** (close move within 25% of the official factor). "
                      f"Overnight 'crashes' below -30% on ex-dates: **{int(fake_crash_raw)} unadjusted vs {int(fake_crash_adj)} adjusted**.\n",
                      _md_table(chk[["symbol", "ex_date", "action_type", "ratio", "price_factor", "raw_return_ratio", "adj_return_ratio", "implied_vs_official"]]
                                .assign(ex_date=lambda x: x["ex_date"].astype(str)).round(4))]
    parts += ["## Calendar check\n", "```json\n" + json.dumps(calendar_check(cfg, start, end), indent=1) + "\n```\n"]
    for name, title in (("reconciliation.json", "Reconciliation vs sec_bhavdata_full"), ("benchmarks.json", "Benchmarks")):
        p = cfg.reports_dir / name
        if p.exists():
            body = json.loads(p.read_text())
            body = body.get("summary", body)
            parts += [f"## {title}\n", "```json\n" + json.dumps(body, indent=1, default=str) + "\n```\n"]
    rt = sorted((cfg.reports_dir / "realtime").glob("stream_*.json"))
    if rt:
        s = json.loads(rt[-1].read_text())
        s.pop("id_gaps", None)
        parts += ["## Real-time stream (latest run)\n", "```json\n" + json.dumps(s, indent=1) + "\n```\n"]
    out = cfg.reports_dir / "quality_summary.md"
    out.write_text("\n".join(parts))
    return str(out)
