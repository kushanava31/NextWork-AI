"""Recognize stored ATS postings and enforce the verified automation scope."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit
from uuid import UUID

from nextmove_ai.discovery.models import Provider
from nextmove_ai.trust.models import Attribution
from nextmove_ai.trust.provenance import board_identity, credible_attribution
from nextmove_ai.trust.urls import UnsafeURL, parse_https

from .models import ApplicationError, Target

_TENANT = r"[a-zA-Z0-9][a-zA-Z0-9_-]*"
_UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
_PATHS = {
    Provider.GREENHOUSE: rf"/({_TENANT})/jobs/([0-9]+)/?",
    Provider.LEVER: rf"/({_TENANT})/({_UUID})(?:/apply)?/?",
    Provider.ASHBY: rf"/({_TENANT})/({_UUID})(?:/application)?/?",
}


@dataclass(frozen=True)
class FixturePortal:
    """Explicit test harness capability. The service never derives it from a listing URL."""

    origin: str
    provider: Provider

    def __post_init__(self) -> None:
        if not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", self.origin):
            raise ValueError(
                "Fixture automation requires an exact IPv4 loopback HTTP origin."
            )
        if not 1024 <= urlsplit(self.origin).port <= 65535:
            raise ValueError(
                "Fixture automation requires an unprivileged loopback port."
            )

    def paths(self, opportunity_id: UUID) -> tuple[str, str]:
        base = f"{self.origin}/{self.provider}/{opportunity_id}"
        return f"{base}/apply", f"{base}/submit"


def _provider_key(url: str, sources: list[dict]) -> tuple[Provider | None, str | None]:
    board = board_identity(url)
    if board is None:
        return None, None
    provider_name, region, tenant = board
    provider = Provider(provider_name)
    path = re.fullmatch(_PATHS[provider], urlsplit(url).path)
    if path is None:
        return None, None
    posting_id = path[2]
    for source in sources:
        reference = Attribution.model_validate(source)
        if (
            reference.available
            and credible_attribution(reference)
            and board_identity(reference.board_url) == board
            and reference.external_id.casefold() == posting_id.casefold()
        ):
            return (
                provider,
                f"{provider}:{region}:{tenant.casefold()}:{posting_id.casefold()}",
            )
    return None, None


def target_from_record(row: dict, fixture: FixturePortal | None = None) -> Target:
    url = row["application_url"]
    try:
        parts = parse_https(url)
    except (UnsafeURL, TypeError):
        raise ApplicationError(
            "invalid_url", "The stored application URL is not a safe HTTPS destination."
        ) from None
    if parts.fragment:
        raise ApplicationError(
            "invalid_url",
            "Review the original posting before opening this application URL.",
        )
    provider, key = _provider_key(url, row["sources"])
    form_url, submit_url = fixture.paths(row["id"]) if fixture else (None, None)
    return Target(
        opportunity_id=row["id"],
        employer=row["company"],
        job_title=row["title"],
        provider=fixture.provider if fixture else provider,
        posting_key=key or f"listing:{row['id']}",
        application_url=url,
        mode="fixture" if fixture else "manual",
        form_url=form_url,
        submit_url=submit_url,
    )
