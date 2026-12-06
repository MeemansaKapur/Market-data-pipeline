"""What has been processed, with checksums. Stored as one JSON file replaced atomically on every update."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

OK, NOT_PUBLISHED, FAILED = "OK", "NOT_PUBLISHED", "FAILED"


@dataclass
class ManifestEntry:
    trade_date: str
    status: str
    source_checksum: str | None = None
    rows_in: int = 0
    rows_clean: int = 0
    rows_quarantined: int = 0
    rows_warned: int = 0
    processed_at: str | None = None
    code_version: str | None = None
    duration_s: float = 0.0
    error: str | None = None
    rule_counts: dict = field(default_factory=dict)
    findings: list = field(default_factory=list)


class Manifest:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._entries: dict[str, ManifestEntry] = {}
        if self.path.exists():
            for k, v in json.loads(self.path.read_text()).items():
                self._entries[k] = ManifestEntry(**v)

    def get(self, d: date) -> ManifestEntry | None:
        return self._entries.get(d.isoformat())

    def record(self, entry: ManifestEntry) -> None:
        self._entries[entry.trade_date] = entry
        self._save()

    def remove(self, d: date) -> None:
        self._entries.pop(d.isoformat(), None)
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({k: asdict(v) for k, v in sorted(self._entries.items())}, indent=1))
        os.replace(tmp, self.path)

    def processed_days(self, code_version: str | None = None) -> set[date]:
        """Days that are done. With code_version, only days processed by that exact code."""
        return {date.fromisoformat(k) for k, e in self._entries.items()
                if e.status == OK and (code_version is None or e.code_version == code_version)}

    def entries(self) -> list[ManifestEntry]:
        return [self._entries[k] for k in sorted(self._entries)]

    def snapshot(self) -> str:
        return self.path.read_text() if self.path.exists() else ""
