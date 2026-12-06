"""Fetcher retry policy with a mocked transport (no network), and the stream's buffered Parquet writes."""
import httpx
import pyarrow.parquet as pq
import pytest

from mdp.realtime.bar_builder import NS_PER_S, Trade
from mdp.realtime.stream import TradeStream
from mdp.sources.base import NotPublished, TransientFetchError
from mdp.sources.http import PoliteHttp


def http_with(statuses):
    calls = []

    def handler(request):
        calls.append(request.url)
        s = statuses[min(len(calls) - 1, len(statuses) - 1)]
        if s == "boom":
            raise httpx.ConnectError("reset by peer")
        return httpx.Response(s, content=b"zipbytes")
    h = PoliteHttp("UA", request_delay_s=0, max_attempts=3, backoff_s=[0])
    h.client = httpx.Client(transport=httpx.MockTransport(handler))
    return h, calls


def test_transient_errors_are_retried_then_succeed():
    h, calls = http_with(["boom", 503, 200])
    assert h.get("https://x/f.zip") == b"zipbytes" and len(calls) == 3


def test_transient_errors_give_up_after_max_attempts():
    h, calls = http_with([503])
    with pytest.raises(TransientFetchError):
        h.get("https://x/f.zip")
    assert len(calls) == 3


@pytest.mark.parametrize("status,exc", [(404, NotPublished), (403, TransientFetchError)])
def test_404_and_403_are_not_retried(status, exc):
    h, calls = http_with([status])
    with pytest.raises(exc):
        h.get("https://x/f.zip")
    assert len(calls) == 1


def test_stream_buffers_and_writes_hourly_parquet(tmp_path):
    s = TradeStream("wss://example", ["btcusdt"], tmp_path, flush_every_n=10)
    t0 = 1_796_585_160 * NS_PER_S
    for i in range(130):                                   # 130 trades over ~2 minutes
        ts = t0 + i * NS_PER_S
        s._handle(Trade("BTCUSDT", 1000 + i, 100.0 + i % 3, 0.5, ts, ts + 40_000_000, False))
    s._bar_buf.extend(s.bars.flush_all())
    s._flush()
    trades = pq.read_table(next((tmp_path / "trades").rglob("*.parquet"))).to_pandas()
    bars = pq.read_table(next((tmp_path / "bars_1m").rglob("*.parquet"))).to_pandas()
    assert len(trades) == 130 and trades["trade_id"].is_monotonic_increasing
    assert bars["trades"].sum() == 130 and len(bars) == 3
    assert s.gaps.completeness()["BTCUSDT"]["missing"] == 0
    assert s.lag.summary()["p50_ms"] == pytest.approx(40.0)
    assert not list(tmp_path.rglob("*.tmp"))
