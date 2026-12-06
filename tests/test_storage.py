"""Atomic partition writes (including a simulated crash), manifest, raw store."""
import os
from datetime import date

import pandas as pd
import pytest

from mdp.sources.base import NotPublished, RawFile
from mdp.storage.manifest import OK, Manifest, ManifestEntry
from mdp.storage.partition_writer import PartitionWriter
from mdp.storage.raw_store import CachedSource, RawStore

D = date(2026, 12, 4)


def frame(v: float) -> pd.DataFrame:
    return pd.DataFrame({"symbol": ["A", "B"], "close": [v, v + 1]})


def test_write_read_roundtrip_and_layout(tmp_path):
    w = PartitionWriter(tmp_path)
    p = w.write(D, frame(1.0))
    assert p == tmp_path / "trade_date=2026-12-04" / "part-0.parquet"
    assert w.read(D)["close"].tolist() == [1.0, 2.0]
    assert w.dates() == [D]
    assert not any(w.staging.iterdir())


def test_crash_during_new_partition_leaves_nothing_visible(tmp_path, monkeypatch):
    w = PartitionWriter(tmp_path)
    monkeypatch.setattr(os, "rename", lambda *a, **k: (_ for _ in ()).throw(OSError("killed")))
    with pytest.raises(OSError):
        w.write(D, frame(1.0))
    assert not w.exists(D) and w.dates() == []
    assert w.cleanup_staging() == 1          # leftover staging dir is removed on next start


def test_crash_during_replace_keeps_old_partition_intact(tmp_path, monkeypatch):
    w = PartitionWriter(tmp_path)
    w.write(D, frame(1.0))
    monkeypatch.setattr(os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("killed")))
    with pytest.raises(OSError):
        w.write(D, frame(9.0))
    assert w.read(D)["close"].tolist() == [1.0, 2.0]


def test_crash_mid_parquet_write(tmp_path, monkeypatch):
    """Killed while the parquet bytes are being written: the half file is only ever in staging."""
    import pyarrow.parquet as pq
    w = PartitionWriter(tmp_path)
    w.write(D, frame(1.0))
    real = pq.write_table

    def half_write(table, where, **kw):
        real(table.slice(0, 1), where, **kw)
        raise KeyboardInterrupt("SIGKILL")
    monkeypatch.setattr(pq, "write_table", half_write)
    with pytest.raises(KeyboardInterrupt):
        w.write(D, frame(5.0))
    assert w.read(D)["close"].tolist() == [1.0, 2.0]


def test_replace_existing_partition(tmp_path):
    w = PartitionWriter(tmp_path)
    w.write(D, frame(1.0))
    w.write(D, frame(3.0))
    assert w.read(D)["close"].tolist() == [3.0, 4.0]


def test_manifest_persists_and_set_difference(tmp_path):
    m = Manifest(tmp_path / "manifest.json")
    m.record(ManifestEntry("2026-12-03", OK, "abc", code_version="v1"))
    m.record(ManifestEntry("2026-12-04", "FAILED", "def", code_version="v1"))
    again = Manifest(tmp_path / "manifest.json")
    assert again.processed_days() == {date(2026, 12, 3)}
    assert again.processed_days("v2") == set()
    assert not (tmp_path / "manifest.json.tmp").exists()


def test_cached_source_fetches_once_and_caches_404(tmp_path):
    class Net:
        name = "x"
        calls = 0
        def fetch(self, d):
            Net.calls += 1
            if d.day == 25:
                raise NotPublished("404")
            return RawFile("x", d, "f.csv", b"bytes")
    store = RawStore(tmp_path)
    src = CachedSource(Net(), store, today=date(2026, 12, 31))
    assert src.fetch(D).content == b"bytes"
    assert src.fetch(D).content == b"bytes"
    for _ in range(2):
        with pytest.raises(NotPublished):
            src.fetch(date(2026, 11, 25))
    assert Net.calls == 2 and src.cache_hits == 1
    assert store.dates("x") == {D}
