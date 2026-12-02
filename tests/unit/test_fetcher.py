import urllib.error
from email.message import Message
from typing import Any

import pytest

from xau.data import dukascopy
from xau.data.dukascopy import RateLimitedError, http_fetcher


class _Resp:
    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def read(self) -> bytes:
        return b"payload"


def _err(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = Message()
    if retry_after:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("u", code, "x", headers, None)


def _patch(monkeypatch: pytest.MonkeyPatch, outcomes: list[Any]) -> list[int]:
    calls: list[int] = []

    def fake(url: str, timeout: float) -> Any:
        calls.append(1)
        out = outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out

    monkeypatch.setattr(dukascopy.urllib.request, "urlopen", fake)
    return calls


def test_429_is_retried_with_backoff_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _patch(monkeypatch, [_err(429), _err(429, "7"), _Resp()])
    sleeps: list[float] = []
    assert http_fetcher(base_delay=2.0, sleep=sleeps.append)("u") == b"payload"
    assert sleeps == [2.0, 7.0] and len(calls) == 3


def test_persistent_429_raises_instead_of_reporting_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch(monkeypatch, [_err(429)] * 3)
    with pytest.raises(RateLimitedError):
        http_fetcher(max_attempts=3, sleep=lambda s: None)("u")


def test_404_is_none_and_other_errors_propagate(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(monkeypatch, [_err(404)])
    assert http_fetcher(sleep=lambda s: None)("u") is None
    _patch(monkeypatch, [_err(500)])
    with pytest.raises(urllib.error.HTTPError):
        http_fetcher(sleep=lambda s: None)("u")
