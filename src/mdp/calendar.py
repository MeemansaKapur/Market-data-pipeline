"""Trading calendar: tells a holiday (normal) from a missing file (a problem)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import yaml


@dataclass
class TradingCalendar:
    holidays: dict[date, str]
    special_sessions: dict[date, str]

    @classmethod
    def from_yaml(cls, path: Path) -> "TradingCalendar":
        raw = yaml.safe_load(Path(path).read_text()) or {}
        conv = lambda d: {(k if isinstance(k, date) else date.fromisoformat(str(k))): v for k, v in (d or {}).items()}
        return cls(conv(raw.get("holidays")), conv(raw.get("special_sessions")))

    def is_trading_day(self, d: date) -> bool:
        if d in self.special_sessions:
            return True
        return d.weekday() < 5 and d not in self.holidays

    def trading_days(self, start: date, end: date) -> list[date]:
        out, d = [], start
        while d <= end:
            if self.is_trading_day(d):
                out.append(d)
            d += timedelta(days=1)
        return out

    def previous_trading_day(self, d: date) -> date:
        d -= timedelta(days=1)
        while not self.is_trading_day(d):
            d -= timedelta(days=1)
        return d
