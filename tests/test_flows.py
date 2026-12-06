"""Retry policy: retry only what can fail for temporary reasons."""
import pytest

pytest.importorskip("prefect")

from mdp.flows import RETRY_DELAYS, _retry_only_transient, fetch_raw, process_day  # noqa: E402
from mdp.sources.base import NotPublished, SchemaError, TransientFetchError  # noqa: E402


class State:
    def __init__(self, exc):
        self.exc = exc

    def result(self):
        raise self.exc


@pytest.mark.parametrize("exc,retry", [
    (TransientFetchError("HTTP 503"), True),
    (NotPublished("not yet"), True),
    (SchemaError("column renamed"), False),
    (KeyError("bug"), False),
])
def test_retry_condition(exc, retry):
    assert _retry_only_transient(None, None, State(exc)) is retry


def test_task_retry_configuration():
    assert fetch_raw.retries == 3 and fetch_raw.retry_delay_seconds == RETRY_DELAYS == [30, 120, 480]
    assert process_day.retries == 0
