from __future__ import annotations

from datetime import date

from ..config import Config
from ..storage.raw_store import CachedSource, RawStore
from .http import PoliteHttp
from .nse_bhavcopy import NseBhavcopySource, NseFullBhavdataSource
from .nse_corporate_actions import NsePrBundleSource


def build_sources(cfg: Config, today: date | None = None) -> tuple[CachedSource, CachedSource, PoliteHttp]:
    """(bhavcopy, full_bhavdata, http). See build_ca_source for the corporate-action bundle."""
    s = cfg.section("sources")
    http = PoliteHttp.from_config(s["http"])
    store = RawStore(cfg.data_root / "raw")
    bhav = CachedSource(NseBhavcopySource(http, s["nse_bhavcopy"]["url_template"]), store, today)
    full = CachedSource(NseFullBhavdataSource(http, s["nse_full_bhavdata"]["url_template"]), store, today)
    return bhav, full, http


def build_ca_source(cfg: Config, http: PoliteHttp | None = None, today: date | None = None) -> CachedSource:
    s = cfg.section("sources")
    http = http or PoliteHttp.from_config(s["http"])
    return CachedSource(NsePrBundleSource(http, s["nse_pr_bundle"]["url_template"]), RawStore(cfg.data_root / "raw"), today)
