"""Source adapter contract and shared HTTP transport behavior."""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import monotonic

import httpx

from ..models import Board, SourcePosting


class SourceError(Exception):
    """A board, page or optional source detail could not be retrieved."""


def _retry_after(header: str | None) -> float | None:
    if not header:
        return None
    try:
        if header.isascii() and header.isdecimal():
            return float(header)
        deadline = parsedate_to_datetime(header)
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=UTC)
        return max(0, (deadline - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return None


class JsonHttpClient:
    """Fetch public JSON with a bounded deadline and retries for transient errors."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.client = client
        self.sleep = sleep
        self._limits: dict[str, asyncio.Lock] = {}
        self._next_request: dict[str, float] = {}
        self._failures: dict[str, int] = {}
        self._open_until: dict[str, float] = {}

    async def _pace(self, provider: str) -> None:
        async with self._limits.setdefault(provider, asyncio.Lock()):
            now = monotonic()
            if self._open_until.get(provider, 0) > now:
                raise SourceError(f"Provider circuit open for {provider}")
            delay = self._next_request.get(provider, 0) - now
            if delay > 0:
                await asyncio.sleep(delay)
            # A deliberately conservative client cap. Written board grants may further limit refresh.
            self._next_request[provider] = monotonic() + 0.25

    def _record_failure(self, provider: str) -> None:
        failures = self._failures.get(provider, 0) + 1
        if failures >= 3:
            self._open_until[provider] = monotonic() + 30
            failures = 0
        self._failures[provider] = failures

    async def get(self, url: httpx.URL) -> object:
        provider = url.host.replace("api.eu.lever.co", "api.lever.co")
        for attempt in range(3):
            delay = 0.5 * 2**attempt
            await self._pace(provider)
            try:
                async with asyncio.timeout(15):
                    response = await self.client.get(
                        url,
                        headers={"Accept": "application/json"},
                        follow_redirects=False,
                    )
            except (httpx.RequestError, TimeoutError) as exc:
                error = f"Request failed ({type(exc).__name__}) for {url}"
            else:
                if response.is_success:
                    self._failures[provider] = 0
                    try:
                        return response.json()
                    except (ValueError, UnicodeError) as exc:
                        raise SourceError(f"Invalid JSON from {url}") from exc

                status = response.status_code
                error = f"HTTP {status} from {url}"
                if status not in {408, 429} and not 500 <= status < 600:
                    raise SourceError(error)
                if (
                    retry_after := _retry_after(response.headers.get("Retry-After"))
                ) is not None:
                    if retry_after > 15:
                        self._open_until[provider] = monotonic() + min(
                            retry_after, 3600
                        )
                        raise SourceError(
                            f"{error}; Retry-After exceeds the 15-second retry budget"
                        )
                    delay = max(delay, retry_after)

            if attempt < 2:
                await self.sleep(delay)

        self._record_failure(provider)
        raise SourceError(f"{error}; exhausted 3 attempts")


def rows_from(payload: object, url: httpx.URL, key: str | None = None) -> list[object]:
    rows = payload.get(key) if key and isinstance(payload, dict) else payload
    if key is not None and not isinstance(payload, dict):
        raise SourceError(f"Expected a JSON object with '{key}' from {url}")
    if not isinstance(rows, list):
        raise SourceError(f"Expected a JSON list from {url}")
    return rows


class OpportunitySource(ABC):
    def __init__(self, http: JsonHttpClient) -> None:
        self.http = http

    @abstractmethod
    def endpoint(self, board: Board) -> httpx.URL:
        """Return the public board API entry point."""

    @abstractmethod
    def pages(self, board: Board) -> AsyncIterator[list[object]]:
        """Yield response pages and raise SourceError if retrieval stops early."""

    @abstractmethod
    def parse(self, row: object, board: Board) -> SourcePosting | None:
        """Translate one record. Return None only for a deliberately unlisted job."""

    async def enrich(self, posting: SourcePosting, board: Board) -> SourcePosting:
        """Retrieve opt-in provider detail where supported."""
        return posting
