"""Employer directory and ATS tenant consistency derived from public source records."""

import tomllib
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from urllib.parse import unquote

from nextmove_ai.storage.identity import normalized_text

from .models import Attribution, EmployerReference, TrustInput
from .urls import UnsafeURL, host_of, parse_https

_GREENHOUSE = frozenset({"boards.greenhouse.io", "job-boards.greenhouse.io"})
_LEVER = frozenset({"jobs.lever.co", "jobs.eu.lever.co"})
_ASHBY = frozenset({"jobs.ashbyhq.com"})
ATS_HOSTS = _GREENHOUSE | _LEVER | _ASHBY


def _path(url: str) -> tuple[str, ...]:
    try:
        parts = parse_https(url)
        path = tuple(unquote(part) for part in parts.path.split("/") if part)
    except UnsafeURL:
        return ()
    return (
        path
        if all(
            part not in {".", ".."} and "/" not in part and "\\" not in part
            for part in path
        )
        else ()
    )


def board_identity(url: str | None) -> tuple[str, str, str] | None:
    host = host_of(url)
    path = _path(url or "")
    if not path:
        return None
    if host in _GREENHOUSE:
        return "greenhouse", "global", path[0]
    if host in _LEVER:
        return "lever", "eu" if host == "jobs.eu.lever.co" else "global", path[0]
    if host in _ASHBY:
        return "ashby", "global", path[0]
    return None


def credible_attribution(source: Attribution) -> bool:
    identity = board_identity(source.board_url)
    if not identity or identity[0] != source.provider or not source.external_id.strip():
        return False
    provider, region, slug = identity
    api = host_of(source.api_url)
    path = _path(source.api_url or "")
    if provider == "greenhouse":
        return api == "boards-api.greenhouse.io" and path == (
            "v1",
            "boards",
            slug,
            "jobs",
        )
    if provider == "lever":
        expected = "api.eu.lever.co" if region == "eu" else "api.lever.co"
        return api == expected and path == ("v0", "postings", slug)
    return api == "api.ashbyhq.com" and path == ("posting-api", "job-board", slug)


@cache
def employer_directory() -> dict[tuple[str, str, str], EmployerReference]:
    text = (
        files("nextmove_ai.trust")
        .joinpath("employers.toml")
        .read_text(encoding="utf-8")
    )
    references = (
        EmployerReference.model_validate(row)
        for row in tomllib.loads(text)["employers"]
    )
    return {
        identity: reference
        for reference in references
        if (identity := board_identity(reference.board_url))
    }


@dataclass(frozen=True)
class Scope:
    attributions: tuple[Attribution, ...]
    employer: EmployerReference | None

    @property
    def official_hosts(self) -> frozenset[str]:
        if not self.employer:
            return frozenset()
        return frozenset(
            host
            for url in (self.employer.website, self.employer.careers_url)
            if (host := host_of(url))
        )

    @property
    def allowed_hosts(self) -> frozenset[str]:
        hosts = set(self.official_hosts)
        for item in self.attributions:
            if item.provider == "greenhouse":
                hosts.update(_GREENHOUSE)
            elif host := host_of(item.board_url):
                hosts.add(host)
        return frozenset(hosts)

    def matches(self, url: str) -> bool:
        if host_of(url) in self.official_hosts:
            return True
        path = _path(url)
        identity = board_identity(url)
        for item in self.attributions:
            if identity != board_identity(item.board_url):
                continue
            if item.provider == "greenhouse":
                if len(path) >= 3 and path[1] == "jobs" and path[2] == item.external_id:
                    return True
            elif len(path) >= 2 and path[1].casefold() == item.external_id.casefold():
                return True
        return False

    def career_link_matches(self, url: str) -> bool:
        target = board_identity(url)
        return bool(
            target
            and self.employer
            and target == board_identity(self.employer.board_url)
        )

    def employer_name_mismatch(self, company: str) -> bool:
        return bool(
            self.employer and self.employer.employer_names and company.strip()
        ) and (
            normalized_text(company)
            not in {normalized_text(name) for name in self.employer.employer_names}
        )


def scope_for(listing: TrustInput, reference: EmployerReference | None = None) -> Scope:
    sources = tuple(
        source for source in listing.sources if credible_attribution(source)
    )
    if reference is None:
        directory = employer_directory()
        reference = next(
            (
                entry
                for source in sources
                if (entry := directory.get(board_identity(source.board_url)))
            ),
            None,
        )
    return Scope(sources, reference)
