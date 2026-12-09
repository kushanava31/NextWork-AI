"""Source adapter contract and shared HTTP transport behavior."""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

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

    async def get(self, url: httpx.URL) -> object:
        for attempt in range(3):
            delay = 0.5 * 2**attempt
            try:
                async with asyncio.timeout(15):
                    response = await self.client.get(
                        url, headers={"Accept": "application/json"}
                    )
            except (httpx.RequestError, TimeoutError) as exc:
                error = f"Request failed ({type(exc).__name__}) for {url}"
            else:
                if response.is_success:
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
                        raise SourceError(
                            f"{error}; Retry-After exceeds the 15-second retry budget"
                        )
                    delay = max(delay, retry_after)

            if attempt < 2:
                await self.sleep(delay)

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
