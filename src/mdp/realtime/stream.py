"""Real-time trade capture: websocket -> bounded queue -> (gap detector, 1-min bars, buffered Parquet writes).

asyncio because the work is waiting on the network. Producer and consumer are decoupled by a bounded queue;
if the consumer falls behind, the queue caps memory and drops are counted and logged (never silent)."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import websockets

from .bar_builder import NS_PER_S, BarBuilder, GapDetector, LagStats, Trade

log = logging.getLogger(__name__)


def parse_binance_trade(msg: str | bytes, recv_ns: int) -> Trade | None:
    m = json.loads(msg)
    d = m.get("data", m)
    if d.get("e") != "trade":
        return None
    return Trade(symbol=d["s"], trade_id=int(d["t"]), price=float(d["p"]), qty=float(d["q"]),
                 ts_utc_ns=int(d["T"]) * 1_000_000, recv_utc_ns=recv_ns, buyer_is_maker=bool(d["m"]))


@dataclass
class StreamStats:
    started_ns: int = field(default_factory=time.time_ns)
    messages: int = 0
    trades: int = 0
    dropped_queue_full: int = 0
    reconnects: int = 0
    disconnect_gaps_s: list[float] = field(default_factory=list)
    max_queue: int = 0
    files_written: int = 0
    rows_written: int = 0
    bars_written: int = 0
    peak_msgs_per_s: int = 0


class TradeStream:
    def __init__(self, url: str, symbols: list[str], out_dir: Path, *, flush_every_s: float = 10,
                 flush_every_n: int = 5000, queue_max: int = 100_000, gap_alert_s: float = 30,
                 bar_lateness_s: float = 2):
        self.url = url + "?streams=" + "/".join(f"{s.lower()}@trade" for s in symbols)
        self.out_dir = Path(out_dir)
        self.flush_every_s, self.flush_every_n = flush_every_s, flush_every_n
        self.queue: asyncio.Queue[Trade | None] = asyncio.Queue(maxsize=queue_max)
        self.gaps = GapDetector(quiet_s=gap_alert_s)
        self.bars = BarBuilder(lateness_s=bar_lateness_s)
        self.lag = LagStats()
        self.stats = StreamStats()
        self._trade_buf: list[Trade] = []
        self._bar_buf: list[dict] = []
        self._just_reconnected: set[str] = set()
        self._stop = asyncio.Event()
        self._file_seq = 0
        self._sec_bucket, self._sec_count = 0, 0

    # ---------------- producer ----------------
    async def _producer(self) -> None:
        backoff = 1.0
        disconnected_at: float | None = None
        while not self._stop.is_set():
            try:
                async with websockets.connect(self.url, open_timeout=10, ping_interval=20, max_queue=4096) as ws:
                    if disconnected_at is not None:
                        gap = time.monotonic() - disconnected_at
                        self.stats.reconnects += 1
                        self.stats.disconnect_gaps_s.append(round(gap, 3))
                        log.warning("reconnected after %.2fs gap; data in that window may be missing", gap)
                        self._just_reconnected = {s for s in self.gaps.last_id}
                    backoff = 1.0
                    async for msg in ws:
                        recv_ns = time.time_ns()
                        self.stats.messages += 1
                        t = parse_binance_trade(msg, recv_ns)
                        if t is None:
                            continue
                        try:
                            self.queue.put_nowait(t)
                        except asyncio.QueueFull:
                            self.stats.dropped_queue_full += 1
                            if self.stats.dropped_queue_full % 1000 == 1:
                                log.warning("queue full: dropped %d trades so far", self.stats.dropped_queue_full)
                        q = self.queue.qsize()
                        if q > self.stats.max_queue:
                            self.stats.max_queue = q
                        if self._stop.is_set():
                            break
            except (OSError, websockets.WebSocketException, asyncio.TimeoutError) as e:
                if self._stop.is_set():
                    break
                disconnected_at = disconnected_at or time.monotonic()
                log.warning("websocket error %s: %s; reconnect in %.0fs", type(e).__name__, e, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)
                continue
            disconnected_at = time.monotonic()
        await self.queue.put(None)

    # ---------------- consumer ----------------
    async def _consumer(self) -> None:
        last_flush = time.monotonic()
        while True:
            try:
                t = await asyncio.wait_for(self.queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                t = ...
            if t is None:
                break
            if t is not ...:
                self._handle(t)
            if len(self._trade_buf) >= self.flush_every_n or time.monotonic() - last_flush >= self.flush_every_s:
                self._flush()
                last_flush = time.monotonic()
        self._bar_buf.extend(self.bars.flush_all())
        self._flush()

    def _handle(self, t: Trade) -> None:
        self.stats.trades += 1
        sec = t.recv_utc_ns // NS_PER_S
        if sec != self._sec_bucket:
            self.stats.peak_msgs_per_s = max(self.stats.peak_msgs_per_s, self._sec_count)
            self._sec_bucket, self._sec_count = sec, 0
        self._sec_count += 1
        across = t.symbol in self._just_reconnected
        self._just_reconnected.discard(t.symbol)
        self.gaps.observe(t, across_reconnect=across)
        self.lag.add((t.recv_utc_ns - t.ts_utc_ns) / 1e6)
        self._trade_buf.append(t)
        self._bar_buf.extend(self.bars.add(t))

    def _write(self, kind: str, table: pa.Table, ts_ns: int) -> None:
        dt = datetime.fromtimestamp(ts_ns / 1e9, tz=timezone.utc)
        folder = self.out_dir / kind / f"date={dt:%Y-%m-%d}" / f"hour={dt:%H}"
        folder.mkdir(parents=True, exist_ok=True)
        self._file_seq += 1
        final = folder / f"part-{self.stats.started_ns}-{self._file_seq:06d}.parquet"
        tmp = final.with_suffix(".parquet.tmp")
        pq.write_table(table, tmp, compression="zstd")
        tmp.rename(final)
        self.stats.files_written += 1

    def _flush(self) -> None:
        if self._trade_buf:
            buf, self._trade_buf = self._trade_buf, []
            # one file per UTC hour touched, so partitions stay hourly
            by_hour: dict[int, list[Trade]] = {}
            for t in buf:
                by_hour.setdefault(t.ts_utc_ns // (3600 * NS_PER_S), []).append(t)
            for trades in by_hour.values():
                table = pa.table({
                    "symbol": [t.symbol for t in trades], "trade_id": pa.array([t.trade_id for t in trades], pa.int64()),
                    "price": [t.price for t in trades], "qty": [t.qty for t in trades],
                    "ts_utc_ns": pa.array([t.ts_utc_ns for t in trades], pa.int64()),
                    "recv_utc_ns": pa.array([t.recv_utc_ns for t in trades], pa.int64()),
                    "buyer_is_maker": [t.buyer_is_maker for t in trades]})
                self._write("trades", table, trades[0].ts_utc_ns)
                self.stats.rows_written += len(trades)
        if self._bar_buf:
            bars, self._bar_buf = self._bar_buf, []
            self._write("bars_1m", pa.Table.from_pylist(bars), bars[0]["minute_utc_ns"])
            self.stats.bars_written += len(bars)

    # ---------------- run ----------------
    async def run(self, duration_s: float) -> dict:
        prod = asyncio.create_task(self._producer())
        cons = asyncio.create_task(self._consumer())
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=duration_s)
        except asyncio.TimeoutError:
            pass
        self._stop.set()
        try:
            await asyncio.wait_for(prod, timeout=15)
        except asyncio.TimeoutError:
            prod.cancel()
            await self.queue.put(None)
        await cons
        return self.summary()

    def summary(self) -> dict:
        elapsed = (time.time_ns() - self.stats.started_ns) / 1e9
        s = self.stats
        return {
            "elapsed_s": round(elapsed, 1), "messages": s.messages, "trades": s.trades,
            "avg_msgs_per_s": round(s.trades / elapsed, 1) if elapsed else 0, "peak_msgs_per_s": s.peak_msgs_per_s,
            "dropped_queue_full": s.dropped_queue_full, "max_queue_depth": s.max_queue,
            "reconnects": s.reconnects, "disconnect_gaps_s": s.disconnect_gaps_s,
            "rows_written": s.rows_written, "bars_written": s.bars_written, "files_written": s.files_written,
            "late_trades": self.bars.late_trades, "duplicates": self.gaps.duplicates, "out_of_order": self.gaps.out_of_order,
            "id_gaps": self.gaps.id_gaps, "time_gaps_count": len(self.gaps.time_gaps),
            "time_gaps_max_s": max((g["seconds"] for g in self.gaps.time_gaps), default=0),
            "completeness": self.gaps.completeness(), "lag": self.lag.summary(),
        }
