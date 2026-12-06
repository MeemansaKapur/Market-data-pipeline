"""Wires the object graph from config (the only place that knows concrete classes)."""
from __future__ import annotations

from datetime import date

from .calendar import TradingCalendar
from .config import Config, code_version
from .corporate_actions.store import CorporateActionStore
from .pipeline import DailyPipeline
from .sources.base import Parser, Source
from .sources.factory import build_ca_source, build_sources
from .storage.raw_store import RawStore
from .sources.nse_bhavcopy import NseBhavcopyParser
from .storage.manifest import Manifest
from .validation.rules import default_rules
from .validation.validator import Validator


def build_ca_store(cfg: Config, http=None, today: date | None = None, offline: bool = False) -> CorporateActionStore:
    ca = cfg.section("corporate_actions")
    return CorporateActionStore(cfg.data_root / "silver" / "reference" / "corporate_actions.parquet",
                                RawStore(cfg.data_root / "raw"),
                                None if offline else build_ca_source(cfg, http, today), cfg.path(ca["manual_file"]))


def build_pipeline(cfg: Config, source: Source | None = None, parser: Parser | None = None,
                   today: date | None = None, ca_store: CorporateActionStore | None = None,
                   with_corporate_actions: bool = True) -> DailyPipeline:
    http = None
    if source is None:
        source, _, http = build_sources(cfg, today)
    if ca_store is None and with_corporate_actions:
        ca_store = build_ca_store(cfg, http, today)
    eq = set(cfg.section("universe")["equity_series"])
    return DailyPipeline(
        source=source, parser=parser or NseBhavcopyParser(),
        validator=Validator(default_rules(cfg.section("validation"))),
        manifest=Manifest(cfg.data_root / "manifest.json"),
        calendar=TradingCalendar.from_yaml(cfg.path(cfg.section("calendar")["holidays_file"])),
        data_root=cfg.data_root, reports_dir=cfg.reports_dir, code_version=code_version(cfg),
        equity_series=eq,
        ca_store=ca_store,
    )
