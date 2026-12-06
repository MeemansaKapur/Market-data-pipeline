"""Shared fixtures. Tests never touch the network: a FakeSource serves real NSE files stored in tests/fixtures."""
from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from mdp.config import Config
from mdp.sources.base import NotPublished, RawFile, Source

FIXTURES = Path(__file__).parent / "fixtures"
PROJECT = Path(__file__).resolve().parents[1]
FIXTURE_DAYS = [date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4)]


def fixture_raw(source: str, d: date) -> RawFile:
    f = next((FIXTURES / source).glob(f"{d:%Y%m%d}__*"))
    return RawFile(source, d, f.name.split("__", 1)[1], f.read_bytes())


class FakeSource(Source):
    """Serves fixture bytes; counts calls so tests can assert nothing was re-fetched."""
    name = "nse_bhavcopy"

    def __init__(self, overrides: dict[date, bytes] | None = None):
        self.calls: list[date] = []
        self.overrides = overrides or {}

    def fetch(self, trade_date: date) -> RawFile:
        self.calls.append(trade_date)
        if trade_date in self.overrides:
            return RawFile(self.name, trade_date, "override.csv.zip", self.overrides[trade_date])
        try:
            return fixture_raw(self.name, trade_date)
        except StopIteration:
            raise NotPublished(str(trade_date))


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    (tmp_path / "config").mkdir()
    shutil.copy(PROJECT / "config" / "holidays.yaml", tmp_path / "config" / "holidays.yaml")
    (tmp_path / "config" / "corporate_actions_manual.csv").write_text("symbol,ex_date,action_type,price_factor,note\n")
    src = (PROJECT / "config" / "pipeline.yaml").read_text()
    (tmp_path / "config" / "pipeline.yaml").write_text(src)
    return Config.load(tmp_path / "config" / "pipeline.yaml")


@pytest.fixture
def make_pipeline(cfg):
    from mdp.factory import build_pipeline

    def _make(source: Source | None = None):
        return build_pipeline(cfg, source=source or FakeSource(), with_corporate_actions=False)
    return _make


def bars(rows: list[dict], **defaults) -> pd.DataFrame:
    """Hand-built canonical rows for rule tests."""
    base = dict(series="EQ", isin="INE000000000", instrument_id=1, name="X", open=100.0, high=101.0, low=99.0,
                close=100.5, last=100.5, prev_close=100.0, settle=100.5, volume=1000, turnover=100500.0, trades=10, lot_size=1)
    base.update(defaults)
    return pd.DataFrame([{**base, **r} for r in rows])
