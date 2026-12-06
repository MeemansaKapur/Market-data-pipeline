import json

import numpy as np

from mdp.realtime.bar_builder import NS_PER_MIN, NS_PER_S, BarBuilder, GapDetector, LagStats, Trade
from mdp.realtime.stream import parse_binance_trade

T0 = 1_796_585_160 * NS_PER_S          # a whole minute


def tr(i, sec, px, qty=1.0, sym="BTCUSDT"):
    ts = T0 + int(sec * NS_PER_S)
    return Trade(sym, i, px, qty, ts, ts + 50_000_000, False)


def test_parse_binance_combined_stream_message():
    msg = json.dumps({"stream": "btcusdt@trade", "data": {"e": "trade", "E": 1796585189810, "s": "BTCUSDT", "t": 6989227067,
                      "p": "46024.07000000", "q": "0.05000000", "T": 1796585189810, "m": True, "M": True}})
    t = parse_binance_trade(msg, recv_ns=1796585189900 * 1_000_000)
    assert (t.symbol, t.trade_id, t.price, t.qty, t.ts_utc_ns) == ("BTCUSDT", 6989227067, 46024.07, 0.05, 1796585189810 * 1_000_000)
    assert (t.recv_utc_ns - t.ts_utc_ns) / 1e6 == 90.0


def test_bar_builder_ohlcv_and_close_on_watermark():
    b = BarBuilder(lateness_s=2)
    out = []
    for t in [tr(1, 1, 100), tr(2, 20, 105, 2), tr(3, 40, 99), tr(4, 59, 101)]:
        out += b.add(t)
    assert out == []                                     # minute not closed yet
    out += b.add(tr(5, 61, 102))                          # watermark 59s < 60s+... still open
    assert out == []
    out += b.add(tr(6, 62.5, 102))                         # watermark passes minute end + lateness
    assert len(out) == 1
    bar = out[0]
    assert (bar["open"], bar["high"], bar["low"], bar["close"], bar["volume"], bar["trades"]) == (100, 105, 99, 101, 5.0, 4)
    assert bar["vwap"] == (100 + 210 + 99 + 101) / 5
    assert bar["minute_utc_ns"] == T0
    b.add(tr(7, 30, 50))                                  # late trade for an emitted bar: counted, not merged
    assert b.late_trades == 1
    rest = b.flush_all()
    assert len(rest) == 1 and rest[0]["minute_utc_ns"] == T0 + NS_PER_MIN


def test_gap_detector_trade_ids_and_quiet_periods():
    g = GapDetector(quiet_s=30)
    for t in [tr(10, 0, 1), tr(11, 1, 1), tr(14, 2, 1), tr(14, 2, 1), tr(13, 3, 1), tr(15, 40, 1)]:
        g.observe(t)
    assert g.id_gaps == [{"symbol": "BTCUSDT", "after_id": 11, "missing": 2, "at_ts_ns": T0 + 2 * NS_PER_S, "across_reconnect": False}]
    assert g.duplicates == 1 and g.out_of_order == 1
    assert len(g.time_gaps) == 1 and g.time_gaps[0]["seconds"] == 38
    assert g.completeness()["BTCUSDT"] == {"received": 4, "expected_by_id": 6, "missing": 2}


def test_lag_stats():
    s = LagStats()
    for v in range(1, 1001):
        s.add(float(v))
    out = s.summary()
    assert out["n"] == 1000 and abs(out["p50_ms"] - 500.5) < 1 and abs(out["p99_ms"] - 990) < 2
