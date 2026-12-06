"""Each rule: a small hand-built frame with exactly one known bad row -> the rule flags that row and nothing else."""
from datetime import date

import pandas as pd
import pytest

from mdp.validation.rules import (DuplicateKey, MissingVsPrevDay, NonNegativeVolume, OhlcConsistency, OnTickGrid,
                                  PositivePrice, PriceJump, RowCountDrift, Severity, StalePrice, ValidationContext, paise)
from mdp.validation.validator import Validator

from .conftest import bars

EQ = {"EQ", "BE", "BZ", "SM", "ST"}
BANDS = [{"below": 250, "tick": 0.01}, {"below": 1000, "tick": 0.05}, {"below": 5000, "tick": 0.10},
         {"below": 10000, "tick": 0.5}, {"below": 20000, "tick": 1.0}, {"below": float("inf"), "tick": 5.0}]
D = date(2026, 12, 4)


def ctx(history=None, **kw) -> ValidationContext:
    h = history if history is not None else pd.DataFrame(columns=["trade_date", "symbol", "series", "isin", "close", "prev_close", "volume"])
    return ValidationContext(D, h, EQ, **kw)


def history(rows):
    return pd.DataFrame([{"series": "EQ", "isin": "INE0", "volume": 100, **r} for r in rows])


def flagged(mask, df):
    return list(df.loc[mask, "symbol"])


def test_paise_is_exact_where_float_equality_fails():
    assert 0.1 + 0.2 != 0.3
    assert paise(pd.Series([0.1 + 0.2])).iloc[0] == paise(pd.Series([0.3])).iloc[0] == 30


def test_duplicate_key():
    df = bars([{"symbol": "A"}, {"symbol": "B"}, {"symbol": "B"}, {"symbol": "B", "series": "BE"}])
    assert flagged(DuplicateKey().check(df, ctx()), df) == ["B", "B"]


def test_positive_price():
    df = bars([{"symbol": "A"}, {"symbol": "ZERO", "close": 0.0}, {"symbol": "NAN", "open": float("nan")}])
    assert flagged(PositivePrice().check(df, ctx()), df) == ["ZERO", "NAN"]


def test_non_negative_volume():
    df = bars([{"symbol": "A"}, {"symbol": "NEG", "volume": -5}, {"symbol": "Z", "volume": 0}])
    assert flagged(NonNegativeVolume().check(df, ctx()), df) == ["NEG"]


def test_ohlc_consistency():
    df = bars([{"symbol": "OK"},
               {"symbol": "HIGH_LT_CLOSE", "high": 100.0, "close": 100.5},
               {"symbol": "LOW_GT_OPEN", "low": 100.05, "open": 100.0},
               {"symbol": "EDGE", "open": 0.1 + 0.2, "low": 0.3, "high": 0.3, "close": 0.3}])  # float noise is not a violation
    assert flagged(OhlcConsistency().check(df, ctx()), df) == ["HIGH_LT_CLOSE", "LOW_GT_OPEN"]


def test_on_tick_grid_uses_band_etf_exception_and_month_end_reference():
    rule = OnTickGrid(BANDS, ["open", "high", "low", "close", "last"])
    df = bars([
        {"symbol": "CHEAP", "open": 100.01, "high": 101.0, "low": 99.0, "close": 100.03, "last": 100.03, "prev_close": 100.0},
        {"symbol": "MID_BAD", "open": 500.0, "high": 501.0, "low": 499.0, "close": 500.03, "last": 500.05, "prev_close": 500.0},
        {"symbol": "ETF", "isin": "INF000000000", "open": 500.0, "high": 501.0, "low": 499.0, "close": 500.03, "last": 500.03, "prev_close": 500.0},
        {"symbol": "BOND", "series": "GS", "open": 500.0, "high": 501.0, "low": 499.0, "close": 500.03, "last": 500.03, "prev_close": 500.0},
        # crossed 250 this month, but tick is fixed from last month's close (240) -> 0.01 is fine
        {"symbol": "CROSSED", "open": 255.0, "high": 256.0, "low": 254.0, "close": 255.03, "last": 255.03, "prev_close": 254.0},
    ])
    h = history([{"trade_date": date(2026, 11, 30), "symbol": "CROSSED", "close": 240.0, "prev_close": 239.0}])
    assert flagged(rule.check(df, ctx(h)), df) == ["MID_BAD"]


def test_price_jump_flags_unexplained_moves_only():
    rule = PriceJump(k=6.0, abs_floor=0.20, window=20, min_history=10)
    hist = []
    for i in range(15):
        d = date(2026, 11, 10 + i)
        for s in ("QUIET", "SPLIT", "VOLATILE", "NORMAL"):
            base = {"VOLATILE": 100 * (1.15 if i % 2 else 0.87)}.get(s, 100.0)
            hist.append({"trade_date": d, "symbol": s, "close": base, "prev_close": 100.0})
    df = bars([{"symbol": "QUIET", "close": 70.0, "low": 69.0, "open": 70.0},    # -30% on a quiet stock
               {"symbol": "SPLIT", "close": 50.0, "low": 49.0, "open": 50.0},    # -50%, but a corporate action today
               {"symbol": "VOLATILE", "close": 75.0, "low": 74.0, "open": 75.0}, # big move, big vol -> not k sigma
               {"symbol": "NORMAL", "close": 101.0}])
    m = rule.check(df, ctx(history(hist), ca_symbols={"SPLIT"}))
    assert flagged(m, df) == ["QUIET"]


def test_stale_price():
    rule = StalePrice(days=3)
    h = history([{"trade_date": date(2026, 12, 2), "symbol": s, "close": 10.0, "prev_close": 10.0} for s in ("STALE", "MOVED", "NOVOL")] +
                [{"trade_date": date(2026, 12, 3), "symbol": s, "close": 10.0, "prev_close": 10.0} for s in ("STALE", "MOVED", "NOVOL")])
    df = bars([{"symbol": "STALE", "close": 10.0, "open": 10.0, "low": 10.0, "high": 10.0},
               {"symbol": "MOVED", "close": 10.05, "open": 10.0, "low": 10.0, "high": 10.1},
               {"symbol": "NOVOL", "close": 10.0, "open": 10.0, "low": 10.0, "high": 10.0, "volume": 0}])
    assert flagged(rule.check(df, ctx(h)), df) == ["STALE"]


def test_missing_vs_prev_day_and_row_count_drift():
    h = history([{"trade_date": date(2026, 12, 3), "symbol": s, "close": 1.0, "prev_close": 1.0} for s in ("A", "B", "GONE")])
    df = bars([{"symbol": "A"}, {"symbol": "B"}])
    f = MissingVsPrevDay().check(df, ctx(h))
    assert len(f) == 1 and f[0].sample == ["GONE"] and f[0].severity is Severity.WARN
    assert RowCountDrift(20, 0.10).check(df, ctx(row_counts=[2] * 10)) == []
    assert len(RowCountDrift(20, 0.10).check(df, ctx(row_counts=[3] * 10))) == 1   # 2 vs 3 = -33%


def test_validator_routes_errors_to_quarantine_and_flags_warnings():
    v = Validator([DuplicateKey(), OhlcConsistency(), OnTickGrid(BANDS, ["close"])])
    df = bars([{"symbol": "GOOD"}, {"symbol": "BADBAR", "high": 90.0}, {"symbol": "OFFTICK", "close": 500.03, "high": 501, "prev_close": 500}])
    r = v.run(df, ctx())
    assert list(r.clean["symbol"]) == ["GOOD", "OFFTICK"]
    assert list(r.quarantine["symbol"]) == ["BADBAR"] and r.quarantine["reasons"].iloc[0] == "ohlc_consistency"
    assert r.clean.set_index("symbol").loc["OFFTICK", "warn_flags"] == "on_tick_grid"
    assert r.rule_counts == {"duplicate_key": 0, "ohlc_consistency": 1, "on_tick_grid": 1}
    assert len(r.clean) + len(r.quarantine) == len(df)          # nothing silently dropped


def test_tuned_rules_sme_tick_rights_entitlements_etf_stale_and_regular_traders():
    rule = OnTickGrid(BANDS, ["close"], {"SM": 0.05})
    df = bars([{"symbol": "SME_OK", "series": "SM", "close": 1892.35, "high": 1900, "prev_close": 1900},    # 0.05 grid, real case
               {"symbol": "SME_BAD", "series": "SM", "close": 120.03, "high": 121, "prev_close": 120}])
    assert flagged(rule.check(df, ctx()), df) == ["SME_BAD"]

    jump = PriceJump(k=6, abs_floor=0.2, window=20, min_history=10, exclude_isin_types=["20"])
    h = history([{"trade_date": date(2026, 12, 3), "symbol": s, "close": 2.58, "prev_close": 2.5} for s in ("STOCK", "X-RE")])
    df = bars([{"symbol": "STOCK", "close": 1.54, "low": 1.5, "open": 1.6, "high": 1.6, "isin": "INE227G01018"},
               {"symbol": "X-RE", "close": 1.54, "low": 1.5, "open": 1.6, "high": 1.6, "isin": "INE227G20034"}])
    assert flagged(jump.check(df, ctx(h)), df) == ["STOCK"]

    stale = StalePrice(days=2, exclude_etfs=True)
    h = history([{"trade_date": date(2026, 12, 3), "symbol": s, "close": 1000.0, "prev_close": 1000.0} for s in ("LIQUID", "STUCK")])
    df = bars([{"symbol": "LIQUID", "isin": "INF732E01037", "close": 1000.0, "open": 1000.0, "high": 1000.0, "low": 1000.0},
               {"symbol": "STUCK", "close": 1000.0, "open": 1000.0, "high": 1000.0, "low": 1000.0}])
    assert flagged(stale.check(df, ctx(h)), df) == ["STUCK"]

    rows = [{"trade_date": date(2026, 12, d), "symbol": "REGULAR", "close": 1.0, "prev_close": 1.0} for d in (1, 2, 3)]
    rows += [{"trade_date": date(2026, 12, 3), "symbol": "OCCASIONAL", "close": 1.0, "prev_close": 1.0}]
    f = MissingVsPrevDay(min_prior_sessions=3).check(bars([{"symbol": "OTHER"}]), ctx(history(rows)))
    assert f[0].sample == ["REGULAR"]
