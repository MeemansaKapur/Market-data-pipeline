"""DailyPipeline: fetch -> raw store -> parse -> detect corporate actions -> validate -> write silver -> report.

Every dependency is injected, so tests pass a fake Source that returns fixture bytes and never touch NSE."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pyarrow as pa

from .calendar import TradingCalendar
from .corporate_actions.store import STRUCTURAL_TYPES, CorporateActionStore, confirm_with_prices
from .schema import CANONICAL
from .sources.base import NotPublished, Parser, SchemaError, Source
from .storage.manifest import FAILED, NOT_PUBLISHED, OK, Manifest, ManifestEntry
from .storage.partition_writer import PartitionWriter
from .validation.report import write_daily_report
from .validation.rules import ValidationContext
from .validation.validator import ValidationResult, Validator

log = logging.getLogger(__name__)

HISTORY_COLS = ["trade_date", "symbol", "series", "isin", "close", "prev_close", "volume"]


@dataclass
class DayResult:
    trade_date: date
    status: str                 # OK | SKIPPED | NOT_PUBLISHED | HOLIDAY | FAILED
    rows_in: int = 0
    rows_clean: int = 0
    rows_quarantined: int = 0
    rows_warned: int = 0
    rule_counts: dict = field(default_factory=dict)
    corporate_actions: int = 0
    seconds: float = 0.0
    error: str | None = None


class HistoryCache:
    """Rolling in-memory window of recent silver partitions, so a backfill doesn't re-read 45 files per day."""

    def __init__(self, writer: PartitionWriter, lookback: int):
        self.writer, self.lookback = writer, lookback
        self._cache: dict[date, pd.DataFrame] = {}

    def window(self, d: date) -> pd.DataFrame:
        dates = [x for x in self.writer.dates() if x < d][-self.lookback:]
        for x in dates:
            if x not in self._cache:
                self._cache[x] = self.writer.read(x)[HISTORY_COLS]
        for x in [x for x in self._cache if x not in dates]:
            del self._cache[x]
        frames = [self._cache[x] for x in dates]
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=HISTORY_COLS)

    def invalidate(self, d: date) -> None:
        self._cache.pop(d, None)


class DailyPipeline:
    def __init__(self, source: Source, parser: Parser, validator: Validator, manifest: Manifest,
                 calendar: TradingCalendar, data_root: Path, reports_dir: Path, *, code_version: str,
                 equity_series: set[str], ca_store: CorporateActionStore | None = None,
                 history_days: int = 45, rule_params: dict | None = None):
        self.source, self.parser, self.validator = source, parser, validator
        self.manifest, self.calendar = manifest, calendar
        self.data_root, self.reports_dir = Path(data_root), Path(reports_dir)
        self.code_version = code_version
        self.equity_series = equity_series
        self.ca_store = ca_store
        self.clean_writer = PartitionWriter(self.data_root / "silver" / "equities",
                                            CANONICAL.append(pa.field("warn_flags", pa.string())))
        self.quarantine_writer = PartitionWriter(self.data_root / "silver" / "quarantine",
                                                 CANONICAL.append(pa.field("reasons", pa.string())))
        self.history = HistoryCache(self.clean_writer, history_days)
        self.rule_params = rule_params or {}
        for w in (self.clean_writer, self.quarantine_writer):
            w.cleanup_staging()

    # ------------------------------------------------------------------ one day
    def run_day(self, d: date, *, force: bool = False) -> DayResult:
        t0 = time.perf_counter()
        try:
            raw = self.source.fetch(d)
        except NotPublished as e:
            status = NOT_PUBLISHED if self.calendar.is_trading_day(d) else "HOLIDAY"
            if status == NOT_PUBLISHED:
                log.warning("ALERT %s is a trading day but no file is published: %s", d, e)
                self.manifest.record(ManifestEntry(d.isoformat(), NOT_PUBLISHED, error=str(e),
                                                   processed_at=_now(), code_version=self.code_version))
            return DayResult(d, status, error=str(e), seconds=time.perf_counter() - t0)

        prev = self.manifest.get(d)
        if (not force and prev and prev.status == OK and prev.source_checksum == raw.checksum
                and prev.code_version == self.code_version and self.clean_writer.exists(d)):
            return DayResult(d, "SKIPPED", prev.rows_in, prev.rows_clean, prev.rows_quarantined, prev.rows_warned,
                             seconds=time.perf_counter() - t0)

        try:
            df = self.parser.parse(raw)
        except SchemaError as e:   # deterministic: never retry, stop and alert
            log.error("ALERT schema check failed for %s: %s", d, e)
            self.manifest.record(ManifestEntry(d.isoformat(), FAILED, raw.checksum, error=f"SchemaError: {e}",
                                               processed_at=_now(), code_version=self.code_version))
            return DayResult(d, FAILED, error=str(e), seconds=time.perf_counter() - t0)

        history = self.history.window(d)
        cas = pd.DataFrame()
        if self.ca_store is not None:
            # actions with ex_date d are announced in earlier bundles; make sure the last few are loaded
            self.ca_store.ensure([*self.calendar.trading_days(d - timedelta(days=10), d)])
            cas = confirm_with_prices(self.ca_store.for_date(d), df, history, self.equity_series)
            todays = self.ca_store.for_date(d)
            explained = set(todays.loc[todays["action_type"].isin(STRUCTURAL_TYPES), "symbol"])
        else:
            explained = set()
        ctx = ValidationContext(d, history, self.equity_series, explained, self._row_counts_before(d), self.rule_params)
        result = self.validator.run(df, ctx)

        self.clean_writer.write(d, result.clean)
        self.quarantine_writer.write(d, result.quarantine)
        self.history.invalidate(d)
        write_daily_report(self.reports_dir / "daily", d, df, result, cas, ctx)

        dt = time.perf_counter() - t0
        self.manifest.record(ManifestEntry(d.isoformat(), OK, raw.checksum, len(df), len(result.clean),
                                           len(result.quarantine), result.rows_warned, _now(), self.code_version,
                                           round(dt, 3), rule_counts=result.rule_counts,
                                           findings=[f"{f.rule}: {f.message}" for f in result.findings]))
        return DayResult(d, OK, len(df), len(result.clean), len(result.quarantine), result.rows_warned,
                         result.rule_counts, len(cas), dt)

    def _row_counts_before(self, d: date) -> list[int]:
        return [e.rows_in for e in self.manifest.entries() if e.status == OK and e.trade_date < d.isoformat()]

    # ------------------------------------------------------------------ many days
    def todo(self, start: date, end: date) -> list[date]:
        """Set difference, not an offset: order-independent, crash-safe, fills holes in the middle."""
        return sorted(set(self.calendar.trading_days(start, end)) - self.manifest.processed_days(self.code_version))

    def backfill(self, start: date, end: date, *, progress: bool = False) -> list[DayResult]:
        out = []
        if self.ca_store is not None:
            self.ca_store.refresh_from_raw()
        for d in self.todo(start, end):      # chronological, so each day sees its full history
            r = self.run_day(d)
            out.append(r)
            if progress:
                print(f"{d} {r.status:13s} rows={r.rows_in:5d} clean={r.rows_clean:5d} quar={r.rows_quarantined:3d} "
                      f"warn={r.rows_warned:4d} ca={r.corporate_actions:2d} {r.seconds:.2f}s", flush=True)
        if self.ca_store is not None:
            self.ca_store.save()
        return out


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
