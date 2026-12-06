"""End-to-end on six real NSE days: idempotency, backfill set-difference, re-processing, schema failure."""
import random
from datetime import date

import pandas as pd

from mdp.storage.query import MarketData

from .conftest import FIXTURE_DAYS, FakeSource

START, END = FIXTURE_DAYS[0], FIXTURE_DAYS[-1]


def test_backfill_loads_all_days(make_pipeline, cfg):
    pipe = make_pipeline()
    res = pipe.backfill(START, END)
    assert [r.status for r in res] == ["OK"] * 6
    assert pipe.clean_writer.dates() == FIXTURE_DAYS
    for r in res:
        assert r.rows_in == r.rows_clean + r.rows_quarantined     # nothing silently dropped
    bars = MarketData(cfg.data_root).get_bars("RELIANCE", START, END)
    assert len(bars) == 6 and bars["close"].iloc[-1] == 1341.6
    assert (cfg.reports_dir / "daily" / "2026-12-04.md").exists()


def test_same_day_twice_is_identical_and_manifest_unchanged(make_pipeline):
    pipe = make_pipeline()
    pipe.backfill(START, END)
    before_df = pipe.clean_writer.read(END)
    before_manifest = pipe.manifest.snapshot()
    r = pipe.run_day(END)
    assert r.status == "SKIPPED"
    assert pipe.manifest.snapshot() == before_manifest
    forced = pipe.run_day(END, force=True)                          # forced reprocess: same output
    assert forced.status == "OK"
    pd.testing.assert_frame_equal(pipe.clean_writer.read(END), before_df)


def test_second_backfill_is_a_noop(make_pipeline):
    src = FakeSource()
    pipe = make_pipeline(src)
    pipe.backfill(START, END)
    assert pipe.backfill(START, END) == []


def test_delete_three_random_days_backfill_restores_exactly_those(make_pipeline):
    src = FakeSource()
    pipe = make_pipeline(src)
    pipe.backfill(START, END)
    gone = sorted(random.Random(7).sample(FIXTURE_DAYS, 3))
    for d in gone:
        pipe.clean_writer.delete(d)
        pipe.manifest.remove(d)
    src.calls.clear()
    res = pipe.backfill(START, END)
    assert [r.trade_date for r in res] == gone
    assert src.calls == gone
    assert pipe.clean_writer.dates() == FIXTURE_DAYS


def test_code_change_triggers_reprocess(make_pipeline):
    pipe = make_pipeline()
    pipe.backfill(START, END)
    pipe.code_version = "different"
    assert len(pipe.todo(START, END)) == 6


def test_changed_source_bytes_trigger_reprocess(make_pipeline):
    from .conftest import fixture_raw
    pipe = make_pipeline()
    pipe.run_day(END)
    other = fixture_raw("nse_bhavcopy", END).content + b""
    pipe.source = FakeSource({END: other})
    assert pipe.run_day(END).status == "SKIPPED"      # same bytes, same checksum
    pipe.source = FakeSource({END: b"PK\x03\x04garbage"})
    assert pipe.run_day(END).status == "FAILED"        # different bytes -> reprocess -> schema error, no retry
    assert pipe.manifest.get(END).status == "FAILED"
    assert pipe.clean_writer.exists(END)                # previous good partition untouched


def test_holiday_vs_missing_file(make_pipeline):
    pipe = make_pipeline()
    assert pipe.run_day(date(2026, 11, 24)).status == "HOLIDAY"        # Guru Nanak Jayanti
    assert pipe.run_day(date(2026, 11, 26)).status == "NOT_PUBLISHED"  # trading day, file absent -> alert
    assert pipe.manifest.get(date(2026, 11, 26)).status == "NOT_PUBLISHED"
    assert pipe.manifest.get(date(2026, 11, 24)) is None


def test_bad_rows_are_quarantined_not_dropped(make_pipeline, cfg):
    import io, zipfile
    from .conftest import fixture_raw
    raw = fixture_raw("nse_bhavcopy", END)
    with zipfile.ZipFile(io.BytesIO(raw.content)) as zf:
        name = zf.namelist()[0]
        text = zf.read(name).decode()
    # corrupt RELIANCE: high below close
    text = text.replace("RELIANCE,EQ,,,,Reliance", "RELIANCE,EQ,,,,Reliance")
    lines = text.splitlines()
    i = next(k for k, l in enumerate(lines) if ",RELIANCE,EQ," in l)
    cols = lines[i].split(",")
    cols[15] = "1300.00"   # HghPric
    lines[i] = ",".join(cols)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, "\n".join(lines) + "\n")
    pipe = make_pipeline(FakeSource({END: buf.getvalue()}))
    r = pipe.run_day(END)
    assert r.rows_quarantined == 1 and r.rows_in == r.rows_clean + 1
    q = MarketData(cfg.data_root).sql("SELECT symbol, reasons FROM {quarantine}")
    assert q.to_dict("records") == [{"symbol": "RELIANCE", "reasons": "ohlc_consistency"}]


def test_pipeline_with_corporate_actions_explains_jump_and_reports(cfg):
    """Manual action effective on a fixture day: the day runs, the report lists it, price_jump is suppressed for it."""
    from mdp.factory import build_ca_store, build_pipeline
    (cfg.root / "config" / "corporate_actions_manual.csv").write_text(
        "symbol,ex_date,action_type,price_factor,note\nRELIANCE,2026-12-04,split,0.5,test\n")
    pipe = build_pipeline(cfg, source=FakeSource(), ca_store=build_ca_store(cfg, offline=True))
    res = pipe.backfill(START, END)
    assert all(r.status == "OK" for r in res) and res[-1].corporate_actions == 1
    report = (cfg.reports_dir / "daily" / "2026-12-04.md").read_text()
    assert "RELIANCE | split" in report and "| False |" in report     # price did not halve -> not confirmed
    from mdp.corporate_actions.adjuster import Adjuster
    Adjuster(cfg.data_root).rebuild(pipe.ca_store.factors())
    g = MarketData(cfg.data_root).get_bars("RELIANCE", START, END, adjusted=True)
    assert g["adj_factor"].tolist() == [0.5] * 5 + [1.0]
