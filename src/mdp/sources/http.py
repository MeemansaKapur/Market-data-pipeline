"""Polite HTTP fetcher: browser-like UA, a delay between requests, retries only for transient errors."""
from __future__ import annotations

import logging
import time

import httpx

from .base import NotPublished, TransientFetchError

log = logging.getLogger(__name__)


class PoliteHttp:
    def __init__(self, user_agent: str, timeout_s: float = 30, request_delay_s: float = 1.0,
                 max_attempts: int = 3, backoff_s: list[float] | None = None):
        self.client = httpx.Client(headers={"User-Agent": user_agent, "Accept": "*/*"},
                                   timeout=timeout_s, follow_redirects=False)
        self.delay = request_delay_s
        self.max_attempts = max_attempts
        self.backoff = backoff_s or [2, 8, 30]
        self._last = 0.0
        self.requests_made = 0

    @classmethod
    def from_config(cls, http_cfg: dict) -> "PoliteHttp":
        return cls(http_cfg["user_agent"], http_cfg.get("timeout_s", 30), http_cfg.get("request_delay_s", 1.0),
                   http_cfg.get("max_attempts", 3), http_cfg.get("backoff_s"))

    def _wait_turn(self) -> None:
        gap = time.monotonic() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last = time.monotonic()

    def get(self, url: str) -> bytes:
        """GET with retries on transient failures. 404 -> NotPublished (no retry here; caller decides)."""
        for attempt in range(1, self.max_attempts + 1):
            self._wait_turn()
            self.requests_made += 1
            try:
                r = self.client.get(url)
            except httpx.TransportError as e:
                err: Exception = TransientFetchError(f"{type(e).__name__}: {e}")
            else:
                if r.status_code == 200:
                    return r.content
                if r.status_code == 404:
                    raise NotPublished(url)
                if r.status_code in (429,) or r.status_code >= 500:
                    err = TransientFetchError(f"HTTP {r.status_code}")
                else:
                    # 403 etc: blocked or wrong URL. Deterministic, don't hammer.
                    raise TransientFetchError(f"HTTP {r.status_code} (not retried)")
            if attempt == self.max_attempts:
                raise err
            wait = self.backoff[min(attempt - 1, len(self.backoff) - 1)]
            log.warning("fetch %s failed (%s); retry %d in %ss", url, err, attempt, wait)
            time.sleep(wait)
        raise AssertionError("unreachable")

    def close(self) -> None:
        self.client.close()
