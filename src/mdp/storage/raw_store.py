"""Bronze layer: files exactly as downloaded, never edited. Also a short-lived 'not published' marker."""
from __future__ import annotations

import json
import os
import time
from datetime import date, datetime, timezone
from pathlib import Path

from ..sources.base import NotPublished, RawFile, Source


class RawStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _dir(self, source: str, d: date) -> Path:
        return self.root / source / f"{d:%Y}"

    def get(self, source: str, d: date) -> RawFile | None:
        folder = self._dir(source, d)
        if not folder.exists():
            return None
        tag = f"{d:%Y%m%d}"
        for f in folder.iterdir():
            if f.name.startswith(tag + "__"):
                return RawFile(source, d, f.name.split("__", 1)[1], f.read_bytes())
        return None

    def put(self, raw: RawFile) -> Path:
        folder = self._dir(raw.source, raw.trade_date)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{raw.trade_date:%Y%m%d}__{raw.filename}"
        tmp = target.with_name("." + target.name + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(raw.content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
        self._missing_path(raw.source, raw.trade_date).unlink(missing_ok=True)
        return target

    def dates(self, source: str) -> set[date]:
        out = set()
        for f in (self.root / source).glob("*/*__*"):
            out.add(datetime.strptime(f.name[:8], "%Y%m%d").date())
        return out

    def size_bytes(self, source: str) -> int:
        return sum(f.stat().st_size for f in (self.root / source).glob("*/*__*"))

    # --- negative cache, so a holiday isn't re-requested on every run -------------------------
    def _missing_path(self, source: str, d: date) -> Path:
        return self.root / source / "_not_published" / f"{d:%Y%m%d}.json"

    def mark_missing(self, source: str, d: date, url: str) -> None:
        p = self._missing_path(source, d)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"url": url, "checked_at": datetime.now(timezone.utc).isoformat()}))

    def recently_missing(self, source: str, d: date, today: date, ttl_s: float = 6 * 3600) -> bool:
        """A 404 for an old date is final; for a recent date (file may be published later) recheck after ttl."""
        p = self._missing_path(source, d)
        if not p.exists():
            return False
        if (today - d).days > 7:
            return True
        return time.time() - p.stat().st_mtime < ttl_s


class CachedSource(Source):
    """Decorator: serve from the raw store if present, else fetch once and store the exact bytes."""

    def __init__(self, inner: Source, store: RawStore, today: date | None = None):
        self.inner, self.store = inner, store
        self.name = inner.name
        self.today = today or date.today()
        self.cache_hits = 0
        self.fetched = 0

    def fetch(self, trade_date: date, *, recheck_missing: bool = False) -> RawFile:
        raw = self.store.get(self.name, trade_date)
        if raw is not None:
            self.cache_hits += 1
            return raw
        if not recheck_missing and self.store.recently_missing(self.name, trade_date, self.today):
            raise NotPublished(f"{self.name} {trade_date} (cached 404)")
        try:
            raw = self.inner.fetch(trade_date)
        except NotPublished as e:
            self.store.mark_missing(self.name, trade_date, str(e))
            raise
        self.store.put(raw)
        self.fetched += 1
        return raw
