"""Plug-in interfaces for external data providers. A format change touches one Parser subclass."""
from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

import pandas as pd


class SourceError(Exception):
    """Base for source problems."""


class NotPublished(SourceError):
    """The provider has no file for this date (holiday, or not published yet). Retriable later."""


class TransientFetchError(SourceError):
    """Network error / 5xx / 429. Safe to retry with backoff."""


class SchemaError(Exception):
    """Raw file doesn't match the expected format. Deterministic: never retry, alert a human."""


@dataclass(frozen=True)
class RawFile:
    source: str
    trade_date: date
    filename: str
    content: bytes

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


class Source(ABC):
    """One external data provider. Knows how to fetch raw bytes for a date."""
    name: str

    @abstractmethod
    def fetch(self, trade_date: date) -> RawFile: ...


class Parser(ABC):
    """Turns one provider's raw format into the canonical schema."""

    @abstractmethod
    def parse(self, raw: RawFile) -> pd.DataFrame: ...
