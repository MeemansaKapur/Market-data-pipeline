"""Trade-level state machines that don't touch the network: 1-minute bars, gap detection, lag stats.
Pure and synchronous, so they're unit-testable with hand-built trades."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

NS_PER_S = 1_000_000_000
NS_PER_MIN = 60 * NS_PER_S


@dataclass(slots=True)
class Trade:
    symbol: str
    trade_id: int
    price: float
    qty: float
    ts_utc_ns: int          # exchange trade time, UTC, integer ns
    recv_utc_ns: int        # local receive time
    buyer_is_maker: bool


@dataclass
class _Bar:
    symbol: str
    minute_ns: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    notional: float = 0.0
    trades: int = 0
    first_id: int = 0
    last_id: int = 0


class BarBuilder:
    """Builds 1-minute bars keyed on exchange time. A bar is closed once the watermark
    (latest trade time seen for that symbol minus `lateness`) passes the end of its minute."""

    def __init__(self, lateness_s: float = 2.0):
        self.lateness_ns = int(lateness_s * NS_PER_S)
        self.open_bars: dict[tuple[str, int], _Bar] = {}
        self.watermark: dict[str, int] = {}
        self.closed_minutes: dict[str, int] = {}   # last minute emitted per symbol
        self.late_trades = 0

    def add(self, t: Trade) -> list[dict]:
        minute = t.ts_utc_ns - t.ts_utc_ns % NS_PER_MIN
        if minute <= self.closed_minutes.get(t.symbol, -1):
            self.late_trades += 1          # bar already emitted; count it, don't silently rewrite history
            return []
        key = (t.symbol, minute)
        b = self.open_bars.get(key)
        if b is None:
            b = self.open_bars[key] = _Bar(t.symbol, minute, t.price, t.price, t.price, t.price,
                                           first_id=t.trade_id, last_id=t.trade_id)
        b.high = max(b.high, t.price)
        b.low = min(b.low, t.price)
        b.close = t.price
        b.volume += t.qty
        b.notional += t.price * t.qty
        b.trades += 1
        b.last_id = t.trade_id
        self.watermark[t.symbol] = max(self.watermark.get(t.symbol, 0), t.ts_utc_ns)
        return self._emit(t.symbol, self.watermark[t.symbol] - self.lateness_ns)

    def _emit(self, symbol: str, upto_ns: int) -> list[dict]:
        out = []
        for key in sorted(k for k in self.open_bars if k[0] == symbol and k[1] + NS_PER_MIN <= upto_ns):
            b = self.open_bars.pop(key)
            self.closed_minutes[symbol] = max(self.closed_minutes.get(symbol, -1), b.minute_ns)
            out.append(self._row(b))
        return out

    def flush_all(self) -> list[dict]:
        out = [self._row(b) for b in sorted(self.open_bars.values(), key=lambda b: (b.symbol, b.minute_ns))]
        self.open_bars.clear()
        return out

    @staticmethod
    def _row(b: _Bar) -> dict:
        return {"symbol": b.symbol, "minute_utc_ns": b.minute_ns, "open": b.open, "high": b.high, "low": b.low,
                "close": b.close, "volume": b.volume, "vwap": b.notional / b.volume if b.volume else None,
                "trades": b.trades, "first_trade_id": b.first_id, "last_trade_id": b.last_id}


@dataclass
class GapDetector:
    """Two kinds of gap: (1) missing trade ids (Binance ids are sequential per symbol, so a hole = lost data);
    (2) time gaps: no trade on a symbol for `quiet_s` (could be a stuck feed)."""
    quiet_s: float = 30.0
    last_id: dict[str, int] = field(default_factory=dict)
    last_ts: dict[str, int] = field(default_factory=dict)
    first_id: dict[str, int] = field(default_factory=dict)
    seen: dict[str, int] = field(default_factory=dict)
    id_gaps: list[dict] = field(default_factory=list)
    time_gaps: list[dict] = field(default_factory=list)
    out_of_order: int = 0
    duplicates: int = 0

    def observe(self, t: Trade, across_reconnect: bool = False) -> None:
        prev = self.last_id.get(t.symbol)
        self.first_id.setdefault(t.symbol, t.trade_id)
        if prev is not None:
            if t.trade_id == prev:
                self.duplicates += 1
                return
            if t.trade_id < prev:
                self.out_of_order += 1
                return
            if t.trade_id > prev + 1:
                self.id_gaps.append({"symbol": t.symbol, "after_id": prev, "missing": t.trade_id - prev - 1,
                                     "at_ts_ns": t.ts_utc_ns, "across_reconnect": across_reconnect})
            quiet = (t.ts_utc_ns - self.last_ts[t.symbol]) / NS_PER_S
            if quiet >= self.quiet_s:
                self.time_gaps.append({"symbol": t.symbol, "seconds": round(quiet, 3), "at_ts_ns": t.ts_utc_ns})
        self.last_id[t.symbol] = t.trade_id
        self.last_ts[t.symbol] = t.ts_utc_ns
        self.seen[t.symbol] = self.seen.get(t.symbol, 0) + 1

    def completeness(self) -> dict[str, dict]:
        out = {}
        for s, n in self.seen.items():
            expected = self.last_id[s] - self.first_id[s] + 1
            out[s] = {"received": n, "expected_by_id": expected, "missing": expected - n}
        return out


class LagStats:
    """Lag = local receive time - exchange trade time. Kept as a compact float32 array of ms."""

    def __init__(self) -> None:
        self._chunks: list[np.ndarray] = []
        self._cur: list[float] = []

    def add(self, lag_ms: float) -> None:
        self._cur.append(lag_ms)
        if len(self._cur) >= 100_000:
            self._chunks.append(np.asarray(self._cur, dtype=np.float32))
            self._cur = []

    def values(self) -> np.ndarray:
        return np.concatenate(self._chunks + [np.asarray(self._cur, dtype=np.float32)])

    def summary(self) -> dict:
        v = self.values()
        if v.size == 0:
            return {"n": 0}
        p = np.percentile(v, [50, 90, 99, 99.9])
        return {"n": int(v.size), "p50_ms": float(p[0]), "p90_ms": float(p[1]), "p99_ms": float(p[2]),
                "p999_ms": float(p[3]), "max_ms": float(v.max()), "min_ms": float(v.min())}
