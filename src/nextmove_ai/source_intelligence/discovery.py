"""Discover ATS targets by following evidence from an operator-approved origin."""

from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from nextmove_ai.discovery.models import Board, Provider
from nextmove_ai.discovery.service import make_sources
from nextmove_ai.discovery.sources.base import JsonHttpClient, SourceError
from nextmove_ai.storage.database import lock_writes
from nextmove_ai.trust.urls import Observation, UnsafeURL, parse_https, probe_url

from .models import EmployerSeed
from .schema import SourceCandidate, SourceEvent, SourcePermission

SUSPENDED_PERMISSION_STATES = ("disabled", "revoked", "restricted")

_HOSTS = {
    "boards.greenhouse.io": Provider.GREENHOUSE,
    "job-boards.greenhouse.io": Provider.GREENHOUSE,
    "jobs.lever.co": Provider.LEVER,
    "jobs.eu.lever.co": Provider.LEVER,
    "jobs.ashbyhq.com": Provider.ASHBY,
}


class CareerLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        attribute = {"a": "href", "iframe": "src"}.get(tag)
        if attribute:
            self.links.extend(
                value for key, value in attrs if key == attribute and value
            )


def identify_board(seed: EmployerSeed, url: str) -> Board | None:
    try:
        parts = parse_https(url)
    except UnsafeURL:
        return None
    provider = _HOSTS.get(parts.hostname or "")
    slug = parts.path.strip("/").split("/")[0]
    if provider == Provider.GREENHOUSE and parts.path.rstrip("/") == "/embed/job_board":
        tokens = parse_qs(parts.query).get("for", [])
        slug = tokens[0] if len(tokens) == 1 else ""
    if (
        provider is None
        or not slug
        or len(slug) > 100
        or slug in {"embed", "jobs", "apply", "company"}
    ):
        return None
    region = "-eu" if parts.hostname == "jobs.eu.lever.co" else ""
    try:
        return Board(
            key=f"{seed.key}-{provider}{region}-{slug}".lower(),
            company=seed.employer,
            company_key=seed.key,
            provider=provider,
            slug=slug,
            board_url=f"https://{parts.hostname}/{slug}",
            lever_eu=bool(region),
        )
    except ValueError:
        return None


def inspect_employer(
    engine: Engine, seed: EmployerSeed, *, probe: Callable[..., Observation] = probe_url
) -> dict:
    origin = str(seed.official_url)
    official_host = parse_https(origin).hostname.removeprefix("www.")
    hosts = frozenset({official_host, f"www.{official_host}"})
    pending = list(dict.fromkeys([origin, *map(str, seed.career_urls)]))
    seen: set[str] = set()
    findings: dict[str, tuple[Board, str]] = {}
    failures = 0
    while pending and len(seen) < 8:
        url = pending.pop(0)
        if url in seen:
            continue
        seen.add(url)
        observation = probe(url, hosts, read_html=True)
        if (
            observation.status != 200
            or observation.blocked
            or observation.truncated
            or not observation.html
        ):
            failures += 1
            continue
        landing = observation.hops[-1]
        parser = CareerLinks()
        parser.feed(observation.html)
        for href in parser.links[:1000]:
            try:
                link = urljoin(landing, href)
                parts = parse_https(link)
            except (ValueError, UnsafeURL):
                continue
            if parts.hostname in hosts and parts.path.strip("/").split("/")[
                -1
            ].lower() in {"careers", "jobs", "join-us", "work-with-us"}:
                pending.append(parts._replace(query="", fragment="").geturl())
            if board := identify_board(seed, link):
                findings.setdefault(board.key, (board, landing))

    return _record_findings(engine, seed, official_host, findings, len(seen), failures)


def record_link(engine: Engine, seed: EmployerSeed, page: str, link: str) -> dict:
    """Record a reviewed official-page link without sending network requests."""
    official_host = parse_https(str(seed.official_url)).hostname.removeprefix("www.")
    if parse_https(page).hostname not in {official_host, f"www.{official_host}"}:
        raise ValueError(
            "Link evidence must identify a page on the reviewed employer domain."
        )
    board = identify_board(seed, link)
    if not board:
        raise ValueError("Link evidence does not identify a supported ATS board.")
    return _record_findings(
        engine, seed, official_host, {board.key: (board, page)}, 0, 0
    )


def _record_findings(
    engine: Engine,
    seed: EmployerSeed,
    official_host: str,
    findings: dict[str, tuple[Board, str]],
    pages: int,
    failures: int,
) -> dict:
    new = 0
    ambiguous = 0
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        for board, page in findings.values():
            region = "eu" if board.lever_eu else "global"
            existing = session.scalar(
                select(SourceCandidate).where(
                    SourceCandidate.provider == board.provider,
                    SourceCandidate.region == region,
                    SourceCandidate.slug == board.slug,
                )
            )
            previous_domain = session.scalar(
                select(SourceCandidate.official_domain)
                .where(SourceCandidate.employer_key == seed.key)
                .limit(1)
            )
            if (existing and existing.employer_key != seed.key) or (
                previous_domain and previous_domain != official_host
            ):
                ambiguous += 1
                session.add(
                    SourceEvent(
                        candidate_key=existing.key if existing else None,
                        occurred_at=now,
                        kind="ambiguous_identity",
                        evidence={
                            "official_domain": official_host,
                            "career_page": page,
                            "provider": board.provider,
                            "board": board.slug,
                        },
                    )
                )
                continue
            if existing:
                existing.evidence = {
                    **existing.evidence,
                    "can_validate": seed.board_validation_permitted,
                    "inspection_reference": seed.inspection_reference,
                    "seed_origin": seed.seed_origin,
                    "reuse_reference": seed.reuse_reference,
                }
                continue
            candidate = SourceCandidate(
                key=board.key,
                employer_key=seed.key,
                official_domain=official_host,
                career_url=page,
                provider=board.provider,
                region=region,
                slug=board.slug,
                board=board.model_dump(mode="json"),
                discovered_at=now,
                state="pending_verification",
                evidence={
                    "identity_reference": seed.identity_reference,
                    "inspection_reference": seed.inspection_reference,
                    "seed_origin": seed.seed_origin,
                    "reuse_reference": seed.reuse_reference,
                    "can_validate": seed.board_validation_permitted,
                    "ats_link": str(board.board_url),
                    "locations": list(seed.locations),
                    "categories": list(seed.categories),
                    "disciplines": list(seed.disciplines),
                },
            )
            session.add(candidate)
            new += 1
        session.add(
            SourceEvent(
                occurred_at=now,
                kind="discovery",
                evidence={
                    "employer": seed.key,
                    "pages": pages,
                    "failures": failures,
                    "new": new,
                    "ambiguous": ambiguous,
                },
            )
        )
    return {
        "pages": pages,
        "failures": failures,
        "new": new,
        "ambiguous": ambiguous,
    }


def _can_validate(session: Session, candidate: SourceCandidate | None) -> bool:
    if not candidate or not candidate.evidence.get("can_validate"):
        return False
    permission = session.get(SourcePermission, candidate.key)
    return not permission or permission.status not in SUSPENDED_PERMISSION_STATES


async def validate_board(engine: Engine, key: str, http: JsonHttpClient) -> dict:
    with Session(engine) as session:
        candidate = session.get(SourceCandidate, key)
        if not _can_validate(session, candidate):
            raise ValueError(
                "Board validation requires a current inspection scope and a board that is not suspended."
            )
        board = Board.model_validate(candidate.board)
    source = make_sources(http)[board.provider]
    endpoint = str(source.endpoint(board))
    try:
        # Validation proves endpoint shape and one parsable record where present.
        # It deliberately stores neither postings nor remote response bodies.
        async with source_validation_page(source, board) as rows:
            if rows and not any(
                _valid_posting(source, row, board) for row in rows[:20]
            ):
                raise SourceError(
                    "The first board page contains no valid posting in its first 20 records."
                )
        outcome = {
            "state": "verified" if rows else "inconclusive_empty",
            "endpoint": endpoint,
            "first_page_listings": len(rows),
        }
    except SourceError as exc:
        outcome = {"state": "unhealthy", "endpoint": endpoint, "error": str(exc)}
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        candidate = session.get_one(SourceCandidate, key)
        if not _can_validate(session, candidate):
            return {"state": "superseded", "endpoint": endpoint}
        now = datetime.now(UTC)
        if outcome["state"] == "verified":
            candidate.verified_at = now
            candidate.state = "verified"
        candidate.evidence = {
            **candidate.evidence,
            "last_validation": outcome,
            "last_validation_at": now.isoformat(),
        }
        session.add(
            SourceEvent(
                candidate_key=key, occurred_at=now, kind="validation", evidence=outcome
            )
        )
    return outcome


def _valid_posting(source, row, board) -> bool:
    try:
        return source.parse(row, board) is not None
    except (ValueError, SourceError):
        return False


@asynccontextmanager
async def source_validation_page(source, board):
    pages = source.pages(board)
    try:
        yield await anext(pages, [])
    finally:
        await pages.aclose()
