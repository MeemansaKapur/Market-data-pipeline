from datetime import date

import pandas as pd

from mdp.calendar import TradingCalendar
from mdp.reconcile import reconcile_day
from mdp.sources.nse_bhavcopy import NseBhavcopyParser, parse_full_bhavdata

from .conftest import PROJECT, fixture_raw


def test_two_nse_products_agree_on_a_real_day():
    d = date(2026, 12, 4)
    ours = NseBhavcopyParser().parse(fixture_raw("nse_bhavcopy", d))
    theirs = parse_full_bhavdata(fixture_raw("nse_full_bhavdata", d))
    r = reconcile_day(ours[["symbol", "series", "close", "volume", "turnover", "trades"]], theirs)
    assert r["matched"] > 3000
    assert r["close_mismatch"] == 0 and r["volume_mismatch"] == 0 and r["trades_mismatch"] == 0


def test_reconcile_detects_a_changed_close():
    ours = pd.DataFrame([{"symbol": "A", "series": "EQ", "close": 10.0, "volume": 5, "turnover": 50.0, "trades": 1}])
    theirs = ours.assign(close=10.05)
    assert reconcile_day(ours, theirs)["close_mismatch"] == 1


def test_calendar():
    cal = TradingCalendar.from_yaml(PROJECT / "config" / "holidays.yaml")
    assert not cal.is_trading_day(date(2026, 1, 26))         # Republic Day
    assert not cal.is_trading_day(date(2026, 12, 5))         # Saturday
    assert cal.is_trading_day(date(2026, 2, 1))              # Budget Sunday special session
    assert cal.previous_trading_day(date(2026, 1, 27)) == date(2026, 1, 23)
    assert len(cal.trading_days(date(2025, 12, 1), date(2026, 12, 4))) == 251
