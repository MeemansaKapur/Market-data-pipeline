"""Config loading. Every threshold lives in config/pipeline.yaml, never in code."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "pipeline.yaml"


@dataclass
class Config:
    raw: dict[str, Any]
    root: Path = field(default=PROJECT_ROOT)

    @classmethod
    def load(cls, path: Path | str | None = None, **overrides: Any) -> "Config":
        path = Path(path) if path else DEFAULT_CONFIG
        raw = yaml.safe_load(path.read_text())
        for dotted, value in overrides.items():
            node = raw
            *parents, leaf = dotted.split(".")
            for p in parents:
                node = node.setdefault(p, {})
            node[leaf] = value
        return cls(raw=raw, root=path.resolve().parents[1])

    def path(self, p: str | Path) -> Path:
        p = Path(p)
        return p if p.is_absolute() else self.root / p

    @property
    def data_root(self) -> Path:
        return self.path(self.raw["paths"]["data_root"])

    @property
    def reports_dir(self) -> Path:
        return self.path(self.raw["paths"]["reports"])

    def section(self, name: str) -> dict[str, Any]:
        return self.raw.get(name, {})

    def fingerprint(self, *sections: str) -> str:
        blob = json.dumps({s: self.raw.get(s) for s in sections}, sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()[:12]


def code_version(cfg: Config) -> str:
    """Version of everything that determines silver output: package source + relevant config.

    If this changes, previously processed days are reprocessed (from raw, without refetching)."""
    h = hashlib.sha256()
    pkg = Path(__file__).resolve().parent
    for f in sorted(pkg.rglob("*.py")):
        rel = f.relative_to(pkg).as_posix()
        if rel.startswith(("realtime/", "cli.py", "flows.py", "benchmarks.py", "reconcile.py")):
            continue
        h.update(rel.encode())
        h.update(f.read_bytes())
    h.update(cfg.fingerprint("universe", "validation", "corporate_actions").encode())
    return h.hexdigest()[:12]
