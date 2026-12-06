"""Corporate-action reference table, rebuilt from the raw PR bundles (bronze) at any time.

ex_date actions with a price factor (split / bonus / consolidation) drive the gold layer; 'structural' actions
(demergers, rights, capital reductions) are used to explain price jumps but have no clean factor."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pandas as pd

from ..sources.base import NotPublished, SchemaError
from ..sources.nse_corporate_actions import NseCorporateActionsParser
from ..storage.raw_store import CachedSource, RawStore

FACTOR_TYPES = {"split", "bonus", "consolidation", "bonus+split", "bonus+consolidation"}
STRUCTURAL_TYPES = FACTOR_TYPES | {"demerger", "merger", "rights", "capital_reduction"}
CA_COLUMNS = ["symbol", "ex_date", "action_type", "price_factor", "ratio", "purpose", "announced_in", "last_seen",
              "status", "source"]


def load_manual(path: Path | None) -> pd.DataFrame:
    if not path or not Path(path).exists():
        return pd.DataFrame(columns=CA_COLUMNS)
    m = pd.read_csv(path, dtype={"symbol": str})
    if m.empty:
        return pd.DataFrame(columns=CA_COLUMNS)
    m["ex_date"] = pd.to_datetime(m["ex_date"]).dt.date
    m = m.rename(columns={"note": "purpose"})
    m["ratio"], m["announced_in"], m["source"] = "", None, "manual"
    return m.reindex(columns=CA_COLUMNS)


class CorporateActionStore:
    def __init__(self, path: Path, raw_store: RawStore, source: CachedSource | None = None,
                 manual_file: Path | None = None, source_name: str = "nse_pr_bundle"):
        self.path = Path(path)
        self.raw_store, self.source, self.manual_file = raw_store, source, manual_file
        self.source_name = source_name
        self.parser = NseCorporateActionsParser()
        self._ingested: set[date] = set()
        self._frames: list[pd.DataFrame] = []
        self._table: pd.DataFrame | None = None
        self._loaded_bundles: set[date] = set()
        self.schema_errors: list[str] = []

    def _ingest(self, d: date) -> None:
        if d in self._ingested:
            return
        raw = self.raw_store.get(self.source_name, d)
        if raw is None and self.source is not None:
            try:
                raw = self.source.fetch(d)
            except NotPublished:
                raw = None
        self._ingested.add(d)
        if raw is None:
            return
        try:
            self._frames.append(self.parser.parse(raw))
            self._loaded_bundles.add(d)
        except SchemaError as e:
            self.schema_errors.append(f"{d}: {e}")
        self._table = None

    def ensure(self, days: list[date]) -> None:
        for d in days:
            self._ingest(d)

    def refresh_from_raw(self) -> None:
        self.ensure(sorted(self.raw_store.dates(self.source_name)))

    def table(self) -> pd.DataFrame:
        """One row per (symbol, ex_date, action_type, purpose) with a status:
        'active' if it is still listed in the last bundle before its ex-date (or that bundle isn't loaded yet),
        'superseded' otherwise. Checked on the backfill: 120/121 factor actions are listed on the eve; the one
        that isn't (AJMERA 15-Jan-2026) was moved to 14-Jan when 15-Jan became a holiday."""
        if self._table is None:
            if self._frames:
                a = pd.concat(self._frames, ignore_index=True).drop(columns="series")
                key = ["symbol", "ex_date", "action_type", "purpose"]
                g = a.groupby(key, dropna=False).agg(price_factor=("price_factor", "first"), ratio=("ratio", "first"),
                                                     announced_in=("announced_in", "min"), last_seen=("announced_in", "max"),
                                                     seen_in=("announced_in", lambda s: set(s))).reset_index()
                bundles = sorted(self._loaded_bundles)
                import bisect

                def eve(ex):
                    i = bisect.bisect_left(bundles, ex) - 1
                    return bundles[i] if i >= 0 else None
                eves = g["ex_date"].map(eve)
                g["status"] = ["active" if (e is None or e in seen) else "superseded" for e, seen in zip(eves, g["seen_in"])]
                g["source"] = "nse_bc"
                t = g.drop(columns="seen_in")
            else:
                t = pd.DataFrame(columns=CA_COLUMNS)
            manual = load_manual(self.manual_file)
            if len(manual):
                keys = set(zip(manual["symbol"], manual["ex_date"]))
                t = t[[k not in keys for k in zip(t["symbol"], t["ex_date"])]]
                manual = manual.assign(status="active")
                t = pd.concat([t, manual], ignore_index=True)
            self._table = t.reindex(columns=CA_COLUMNS).reset_index(drop=True)
        return self._table

    def active(self) -> pd.DataFrame:
        t = self.table()
        return t[t["status"] == "active"]

    def for_date(self, d: date) -> pd.DataFrame:
        t = self.active()
        return t[t["ex_date"] == d]

    def factors(self) -> pd.DataFrame:
        """One factor per (symbol, ex_date): the product of every distinct active action that day
        (a split and a bonus on the same ex-date both apply)."""
        t = self.active()
        f = t[t["action_type"].isin(FACTOR_TYPES) & t["price_factor"].notna()]
        if f.empty:
            return pd.DataFrame(columns=["symbol", "ex_date", "action_type", "ratio", "price_factor", "source"])
        return (f.groupby(["symbol", "ex_date"], as_index=False)
                 .agg(action_type=("action_type", "+".join), ratio=("ratio", " & ".join),
                      price_factor=("price_factor", "prod"), source=("source", "first")))

    def save(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name("." + self.path.name + ".tmp")
        self.table().to_parquet(tmp, index=False)
        os.replace(tmp, self.path)
        return self.path


def confirm_with_prices(actions: pd.DataFrame, today: pd.DataFrame, history: pd.DataFrame,
                        equity_series: set[str]) -> pd.DataFrame:
    """Cross-check official factors against what the prices did: implied = close / previous close.
    For a 1:10 split we expect implied ~ 0.1; ratio_to_official = implied / factor should be ~1."""
    f = actions[actions["action_type"].isin(FACTOR_TYPES) & actions["price_factor"].notna()]
    if "ratio" not in f:
        f = f.assign(ratio="")
    if len(f):
        f = f.groupby("symbol", as_index=False).agg(action_type=("action_type", "+".join), ratio=("ratio", " & ".join),
                                                    price_factor=("price_factor", "prod"))
    if f.empty:
        return f.assign(implied=pd.Series(dtype=float), ratio_to_official=pd.Series(dtype=float), confirmed=pd.Series(dtype=bool))
    h = history[history["series"].isin(equity_series)].sort_values("trade_date").drop_duplicates("symbol", keep="last")
    prev = h.set_index("symbol")["close"]
    t = today[today["series"].isin(equity_series)].drop_duplicates("symbol").set_index("symbol")["close"]
    implied = f["symbol"].map(t) / f["symbol"].map(prev)
    ratio = implied / f["price_factor"]
    return f.assign(implied=implied.values, ratio_to_official=ratio.values,
                    confirmed=((ratio - 1).abs() <= 0.25).fillna(False).values)
