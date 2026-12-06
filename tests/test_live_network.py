"""Live smoke test against NSE (one request). Excluded by default; run with:  pytest -m network"""
from datetime import date

import pytest

from mdp.config import Config
from mdp.sources.http import PoliteHttp
from mdp.sources.nse_bhavcopy import NseBhavcopyParser, NseBhavcopySource


@pytest.mark.network
def test_live_nse_bhavcopy_still_parses():
    cfg = Config.load()
    src = NseBhavcopySource(PoliteHttp.from_config(cfg.section("sources")["http"]), cfg.section("sources")["nse_bhavcopy"]["url_template"])
    df = NseBhavcopyParser().parse(src.fetch(date(2026, 12, 4)))
    assert len(df) > 3000 and {"RELIANCE", "TCS", "INFY"} <= set(df["symbol"])
