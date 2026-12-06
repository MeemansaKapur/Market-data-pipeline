"""Validation rules (Strategy pattern). Row rules return a boolean mask (True = row violates);
dataset rules return file-level findings. Vectorised over whole columns, never row-by-row loops.

Prices are compared as integer paise (round(price * 100)), never with float ==."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

import numpy as np
import pandas as pd


class Severity(str, Enum):
    ERROR = "ERROR"   # row goes to quarantine
    WARN = "WARN"     # row kept, flagged


def paise(s: pd.Series) -> pd.Series:
    """Rupees -> integer paise. NSE prices have at most 2 decimals, so this is exact."""
    return np.round(s.astype("float64") * 100).astype("Int64")


@dataclass
class ValidationContext:
    trade_date: date
    history: pd.DataFrame                       # previous clean days: trade_date, symbol, series, isin, close, prev_close, volume
    equity_series: set[str]
    ca_symbols: set[str] = field(default_factory=set)       # symbols with a corporate action effective today
    row_counts: list[int] = field(default_factory=list)     # previous days' raw row counts, oldest first
    params: dict = field(default_factory=dict)

    @property
    def prev_dates(self) -> list[date]:
        return sorted(self.history["trade_date"].unique()) if len(self.history) else []


@dataclass
class Finding:
    rule: str
    severity: Severity
    message: str
    count: int = 0
    sample: list = field(default_factory=list)


class Rule(ABC):
    name: str
    severity: Severity
    description: str = ""


class RowRule(Rule):
    @abstractmethod
    def check(self, df: pd.DataFrame, ctx: ValidationContext) -> pd.Series: ...


class DatasetRule(Rule):
    @abstractmethod
    def check(self, df: pd.DataFrame, ctx: ValidationContext) -> list[Finding]: ...


# ----------------------------------------------------------------------------- row rules: ERROR
class DuplicateKey(RowRule):
    name, severity = "duplicate_key", Severity.ERROR
    description = "(symbol, series, trade_date) must be unique"

    def check(self, df, ctx):
        return df.duplicated(["symbol", "series"], keep=False)


class PositivePrice(RowRule):
    name, severity = "positive_price", Severity.ERROR
    description = "open/high/low/close present and > 0"

    def check(self, df, ctx):
        px = df[["open", "high", "low", "close"]]
        return (px.isna() | (px <= 0)).any(axis=1)


class NonNegativeVolume(RowRule):
    name, severity = "non_negative_volume", Severity.ERROR
    description = "volume, trades, turnover present and >= 0"

    def check(self, df, ctx):
        v = df[["volume", "trades", "turnover"]]
        return (v.isna() | (v < 0)).any(axis=1).astype(bool)


class OhlcConsistency(RowRule):
    name, severity = "ohlc_consistency", Severity.ERROR
    description = "low <= min(open, close), high >= max(open, close), low <= high (in paise)"

    def check(self, df, ctx):
        o, h, l, c = (paise(df[k]) for k in ("open", "high", "low", "close"))
        bad = (l > o) | (l > c) | (h < o) | (h < c) | (l > h)
        return bad.fillna(False).astype(bool)


# ----------------------------------------------------------------------------- row rules: WARN
class OnTickGrid(RowRule):
    """Tick size depends on a price band. Tuned against real data: NSE fixes a stock's tick from the
    previous month-end close (not today's price), and ETFs/MF units (ISIN 'INF...') trade at Rs 0.01."""
    name, severity = "on_tick_grid", Severity.WARN
    description = "traded prices are multiples of the instrument's tick size"

    def __init__(self, bands: list[dict], fields: list[str], by_series: dict[str, float] | None = None):
        self.edges = np.array([float(b["below"]) for b in bands])
        self.ticks_paise = np.array([round(float(b["tick"]) * 100) for b in bands], dtype=np.int64)
        self.fields = fields
        self.by_series = {k: round(float(v) * 100) for k, v in (by_series or {}).items()}

    def reference_price(self, df: pd.DataFrame, ctx: ValidationContext) -> pd.Series:
        ref = df["prev_close"].astype("float64").copy()
        h = ctx.history
        if len(h):
            month_start = pd.Timestamp(ctx.trade_date).replace(day=1).date()
            prev_month = h[h["trade_date"] < month_start]
            if len(prev_month):
                last_day = prev_month["trade_date"].max()
                me = prev_month[prev_month["trade_date"] == last_day].drop_duplicates("symbol").set_index("symbol")["close"]
                ref = df["symbol"].map(me).astype("float64").fillna(ref)
        return ref.fillna(df["close"])

    def tick_paise(self, df, ctx) -> np.ndarray:
        ref = self.reference_price(df, ctx).to_numpy()
        idx = np.clip(np.searchsorted(self.edges, ref, side="right"), 0, len(self.ticks_paise) - 1)
        t = self.ticks_paise[idx]
        etf = df["isin"].fillna("").str.startswith("INF").to_numpy()
        t = np.where(etf, 1, t)
        if self.by_series:
            fixed = df["series"].map(self.by_series).to_numpy(dtype="float64", na_value=np.nan)
            t = np.where(np.isnan(fixed), t, fixed).astype(np.int64)
        return t

    def check(self, df, ctx):
        eq = df["series"].isin(ctx.equity_series).to_numpy()
        t = self.tick_paise(df, ctx)
        off = np.zeros(len(df), dtype=bool)
        for f in self.fields:
            p = paise(df[f]).to_numpy(dtype="float64", na_value=0)
            off |= (np.mod(p, t) != 0)
        return pd.Series(off & eq, index=df.index)


def isin_type(isin: pd.Series) -> pd.Series:
    """Indian ISIN: IN + issuer type (E/F/...) + 4-char issuer + 2-digit security type + serial + check digit."""
    return isin.fillna("").str[7:9]


def _last_close_by_symbol(history: pd.DataFrame, equity_series: set[str]) -> pd.Series:
    h = history[history["series"].isin(equity_series)]
    return h.sort_values("trade_date").drop_duplicates("symbol", keep="last").set_index("symbol")["close"]


class PriceJump(RowRule):
    """|log(close / our previous close)| beyond k x rolling vol (and an absolute floor),
    unless a corporate action explains it. Vol uses exchange prev_close, which NSE adjusts for actions."""
    name, severity = "price_jump", Severity.WARN
    description = "daily return beyond k x 20-day volatility, not explained by a corporate action"

    def __init__(self, k: float, abs_floor: float, window: int, min_history: int, exclude_isin_types: list[str] | None = None):
        self.k, self.abs_floor, self.window, self.min_history = k, abs_floor, window, min_history
        self.exclude_isin_types = set(exclude_isin_types or [])

    def check(self, df, ctx):
        if not len(ctx.history):
            return pd.Series(False, index=df.index)
        h = ctx.history[ctx.history["series"].isin(ctx.equity_series)].copy()
        h["r"] = np.log(h["close"] / h["prev_close"])
        h = h.replace([np.inf, -np.inf], np.nan).dropna(subset=["r"]).sort_values("trade_date")
        recent = h.groupby("symbol").tail(self.window)
        stats = recent.groupby("symbol")["r"].agg(["std", "count"])
        prev = _last_close_by_symbol(ctx.history, ctx.equity_series)
        r = np.log(df["close"] / df["symbol"].map(prev).astype("float64"))
        vol = df["symbol"].map(stats["std"]).astype("float64")
        n = df["symbol"].map(stats["count"]).fillna(0)
        threshold = np.where(n >= self.min_history, np.maximum(self.k * vol.fillna(0), self.abs_floor), self.abs_floor)
        jump = (r.abs() > threshold).fillna(False)
        eq = df["series"].isin(ctx.equity_series) & ~isin_type(df["isin"]).isin(self.exclude_isin_types)
        explained = df["symbol"].isin(ctx.ca_symbols)
        return (jump & eq & ~explained).astype(bool)


class StalePrice(RowRule):
    name, severity = "stale_price", Severity.WARN
    description = "close unchanged for N consecutive trading days while volume > 0"

    def __init__(self, days: int, exclude_etfs: bool = False):
        self.days, self.exclude_etfs = days, exclude_etfs

    def check(self, df, ctx):
        need = self.days - 1
        dates = ctx.prev_dates[-need:] if need > 0 else []
        if len(dates) < need:
            return pd.Series(False, index=df.index)
        h = ctx.history[ctx.history["trade_date"].isin(dates) & (ctx.history["volume"] > 0)]
        h = h.assign(cp=paise(h["close"]))
        g = h.groupby(["symbol", "series"])["cp"].agg(["nunique", "count", "first"])
        g = g[(g["count"] == need) & (g["nunique"] == 1)]
        key = pd.MultiIndex.from_frame(df[["symbol", "series"]])
        same = pd.Series(key.isin(g.index), index=df.index)
        firsts = pd.Series(g["first"].reindex(key).to_numpy(), index=df.index)
        stale = same & (paise(df["close"]) == firsts).fillna(False) & (df["volume"] > 0)
        if self.exclude_etfs:
            stale &= ~df["isin"].fillna("").str.startswith("INF")
        return (stale & df["series"].isin(ctx.equity_series)).astype(bool)


# ----------------------------------------------------------------------------- dataset rules
class MissingVsPrevDay(DatasetRule):
    name, severity = "missing_vs_prev_day", Severity.WARN
    description = "equity symbol traded on the previous trading day but absent today"

    def __init__(self, max_listed: int = 50, min_prior_sessions: int = 1):
        self.max_listed, self.min_prior = max_listed, max(1, min_prior_sessions)

    def check(self, df, ctx):
        if len(ctx.prev_dates) < self.min_prior:
            return []
        recent = ctx.prev_dates[-self.min_prior:]
        prev_day = recent[-1]
        h = ctx.history[ctx.history["trade_date"].isin(recent) & ctx.history["series"].isin(ctx.equity_series)]
        sessions = h.groupby("symbol")["trade_date"].nunique()
        regular = set(sessions[sessions == len(recent)].index)     # traded in every one of the last N sessions
        missing = sorted(regular - set(df["symbol"]))
        if not missing:
            return []
        return [Finding(self.name, self.severity, f"{len(missing)} symbols that traded in each of the last {len(recent)} sessions (to {prev_day}) are absent today",
                        len(missing), missing[: self.max_listed])]


class RowCountDrift(DatasetRule):
    name, severity = "row_count_drift", Severity.WARN
    description = "row count vs median of previous N days beyond +/- X% (catches partial downloads)"

    def __init__(self, window: int, max_pct: float):
        self.window, self.max_pct = window, max_pct

    def check(self, df, ctx):
        hist = ctx.row_counts[-self.window:]
        if len(hist) < 5:
            return []
        med = float(np.median(hist))
        drift = len(df) / med - 1
        if abs(drift) > self.max_pct:
            return [Finding(self.name, self.severity, f"{len(df)} rows vs 20-day median {med:.0f} ({drift:+.1%})", 1)]
        return []


def default_rules(vcfg: dict) -> list[Rule]:
    return [
        DuplicateKey(), PositivePrice(), NonNegativeVolume(), OhlcConsistency(),
        OnTickGrid(vcfg["tick_bands"], vcfg["tick_price_fields"], vcfg.get("tick_by_series")),
        PriceJump(**vcfg["price_jump"]),
        StalePrice(**vcfg["stale_price"]),
        MissingVsPrevDay(**vcfg.get("missing_vs_prev_day", {})),
        RowCountDrift(**vcfg["row_count_drift"]),
    ]
