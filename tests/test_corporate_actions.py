from datetime import date

import pandas as pd
import pytest

from mdp.corporate_actions.adjuster import Adjuster
from mdp.corporate_actions.store import CorporateActionStore, confirm_with_prices
from mdp.sources.nse_corporate_actions import NseCorporateActionsParser, classify_purpose
from mdp.storage.partition_writer import PartitionWriter
from mdp.storage.query import MarketData
from mdp.storage.raw_store import RawStore

from .conftest import fixture_raw


@pytest.mark.parametrize("purpose,expected", [
    ("FVSPLT FRM RS 10 TO RE 1", ("split", 0.1)),
    ("FV SPLT FRM RS 10 TO 1", ("split", 0.1)),                 # real: V2RETAIL 2026-03-25, no currency on '1'
    ("RIGHTS 8:1 @ PRM RS 0/-", ("rights", None)),
    ("FACE VALUE SPLIT (SUB-DIVISION) - FROM RS 10/- PER SHARE TO RS 2/- PER SHARE", ("split", 0.2)),
    ("BONUS 1:1", ("bonus", 0.5)),
    ("BONUS 2:1", ("bonus", 1 / 3)),
    ("BONUS 1:10", ("bonus", 10 / 11)),
    ("FV CONSL FRM RE 1 TO RS 10", ("consolidation", 10.0)),
    ("INTERIM DIVIDEND - RS 5 PER SHARE", ("dividend", None)),
    ("DEMERGER", ("demerger", None)),
    ("ANNUAL GENERAL MEETING", ("other", None)),
])
def test_classify_purpose(purpose, expected):
    kind, factor, _ = classify_purpose(purpose)
    assert kind == expected[0]
    assert factor == pytest.approx(expected[1]) if expected[1] else factor is None


def test_real_bc_file_has_angelone_split():
    df = NseCorporateActionsParser().parse(fixture_raw("nse_pr_bundle", date(2026, 2, 25)))
    a = df[(df.symbol == "ANGELONE") & (df.series == "EQ")].iloc[0]
    assert (a.ex_date, a.action_type, a.price_factor) == (date(2026, 2, 26), "split", 0.1)


def test_store_merges_manual_override(tmp_path):
    raw = RawStore(tmp_path / "raw")
    raw.put(fixture_raw("nse_pr_bundle", date(2026, 2, 25)))
    manual = tmp_path / "manual.csv"
    manual.write_text("symbol,ex_date,action_type,price_factor,note\nANGELONE,2026-02-26,split,0.5,corrected by ops\n")
    store = CorporateActionStore(tmp_path / "ca.parquet", raw, manual_file=manual)
    store.refresh_from_raw()
    f = store.factors()
    a = f[f.symbol == "ANGELONE"]
    assert len(a) == 1 and a.iloc[0].price_factor == 0.5 and a.iloc[0].source == "manual"
    store.save()
    assert len(pd.read_parquet(tmp_path / "ca.parquet")) == len(store.table())


def _silver(tmp_path, rows):
    w = PartitionWriter(tmp_path / "silver" / "equities")
    df = pd.DataFrame(rows)
    for d, g in df.groupby("trade_date"):
        w.write(d, g)


def test_adjuster_removes_fake_split_crash(tmp_path):
    days = [date(2026, 2, 24), date(2026, 2, 25), date(2026, 2, 26), date(2026, 2, 27)]
    closes = [2500.0, 2490.0, 249.0, 251.0]             # 1:10 split effective 26-Feb
    _silver(tmp_path, [{"trade_date": d, "symbol": "ANGELONE", "series": "EQ", "open": c, "high": c, "low": c,
                        "close": c, "prev_close": c, "volume": 100} for d, c in zip(days, closes)])
    factors = pd.DataFrame([{"symbol": "ANGELONE", "ex_date": date(2026, 2, 26), "action_type": "split",
                             "ratio": "FV 10->1", "price_factor": 0.1, "source": "nse_bc"}])
    out = Adjuster(tmp_path).rebuild(factors)
    g = MarketData(tmp_path).get_bars("ANGELONE", adjusted=True)
    assert g["adj_close"].round(4).tolist() == [250.0, 249.0, 249.0, 251.0]
    assert g["adj_volume"].tolist() == [1000, 1000, 100, 100]
    assert g["close"].tolist() == closes                    # silver untouched
    rets = g["adj_close"].pct_change().dropna()
    assert rets.min() > -0.05                               # no fake -90% day
    # rebuilding publishes a new version atomically and removes the old one
    out2 = Adjuster(tmp_path).rebuild(factors.iloc[0:0])
    assert MarketData(tmp_path).get_bars("ANGELONE", adjusted=True)["adj_factor"].eq(1.0).all()
    assert len(list((tmp_path / "gold" / "_versions").iterdir())) == 1 and out2["version"] != out["version"]


def test_confirm_with_prices():
    actions = pd.DataFrame([{"symbol": "A", "action_type": "split", "price_factor": 0.1},
                            {"symbol": "B", "action_type": "bonus", "price_factor": 0.5}])
    hist = pd.DataFrame([{"trade_date": date(2026, 1, 1), "symbol": s, "series": "EQ", "close": c} for s, c in (("A", 1000.0), ("B", 100.0))])
    today = pd.DataFrame([{"symbol": "A", "series": "EQ", "close": 101.0}, {"symbol": "B", "series": "EQ", "close": 99.0}])
    out = confirm_with_prices(actions, today, hist, {"EQ"}).set_index("symbol")
    assert out.loc["A", "confirmed"] and not out.loc["B", "confirmed"]


def test_combined_purpose_string_multiplies():
    kind, factor, ratio = classify_purpose("FVSPLT FRM RS 10 TO RE 1/BONUS 1:2")
    assert kind == "bonus+split" and factor == pytest.approx(0.1 * 2 / 3)


@pytest.mark.parametrize("purpose,kind", [("DIV - RS 5 PER SH", "dividend"), ("INTDIV - RE 0.50 PER SH", "dividend"),
                                          ("INT PAYMENT/PART REDMPTN", "debt_service"), ("BUY BACK", "buyback"),
                                          ("RGHTS 5:31 @PRM RS 75.70", "rights"), ("RHTS 161:250@PRM RE 0.45", "rights"),
                                          ("DIV/SPDV RS 80 & RS 50", "dividend"), ("INTDVSPDVRS 7.50 & 86.50", "dividend"),
                                          ("DISTRIBUTN- RS 6.47", "distribution"), ("MERGER", "merger"), ("CAP RED", "capital_reduction"),
                                          ("FSTFINCL RS 7.90 PR SH", "call_money"), ("INTRST PAYMNT/PRT RDMPTN", "debt_service"),
                                          ("SCH AGMT-BONUS NCRPS 3:1", "other")])   # preference-share bonus: must NOT adjust equity
def test_real_purpose_spellings(purpose, kind):
    assert classify_purpose(purpose)[0] == kind


def _store_with(tmp_path, bundles: dict) -> CorporateActionStore:
    """bundles: {bundle_date: [(symbol, ex_date, purpose), ...]} written as real-format PR zips."""
    import io, zipfile
    from mdp.sources.base import RawFile
    raw = RawStore(tmp_path / "raw")
    for bd, rows in bundles.items():
        csv = "SERIES,SYMBOL,SECURITY,RECORD_DT,BC_STRT_DT,BC_END_DT,EX_DT,ND_STRT_DT,ND_END_DT,PURPOSE\n" + "".join(
            f"EQ,{s},X Ltd,{ex},,,{ex},,,{p}\n" for s, ex, p in rows)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(f"bc{bd:%d%m%Y}.csv", csv)
        raw.put(RawFile("nse_pr_bundle", bd, f"PR{bd:%d%m%y}.zip", buf.getvalue()))
    s = CorporateActionStore(tmp_path / "ca.parquet", raw)
    s.refresh_from_raw()
    return s


def test_split_and_bonus_same_day_multiply(tmp_path):
    s = _store_with(tmp_path, {date(2025, 12, 11): [("BHARATRAS", "2025-12-12", "FVSPLT FRM RS 10 TO RS 5"),
                                                    ("BHARATRAS", "2025-12-12", "BONUS 1:1")]})
    f = s.factors()
    assert len(f) == 1 and f.iloc[0].price_factor == pytest.approx(0.25)


def test_revised_ex_date_supersedes_old_announcement(tmp_path):
    """Real case: AJMERA split announced for 15-Jan-2026; 15-Jan became a holiday, later bundles say 14-Jan."""
    p = "FVSPLT FRM RS 10 TO RS 2"
    s = _store_with(tmp_path, {date(2025, 12, 31): [("AJMERA", "2026-01-15", p)],
                               date(2026, 1, 12): [("AJMERA", "2026-01-14", p)],
                               date(2026, 1, 13): [("AJMERA", "2026-01-14", p)],
                               date(2026, 1, 14): []})
    t = s.table().set_index("ex_date")
    assert t.loc[date(2026, 1, 15), "status"] == "superseded" and t.loc[date(2026, 1, 14), "status"] == "active"
    assert s.factors()["ex_date"].tolist() == [date(2026, 1, 14)]
