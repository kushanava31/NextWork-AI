"""Assess the stored catalogue with optional narrowly scoped live observations."""

from collections.abc import Callable
from uuid import UUID

from pydantic import AwareDatetime, TypeAdapter, ValidationError
from sqlalchemy import Engine

from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.storage.queries import search

from .engine import assess, duplicate_index
from .models import Assessment, TrustInput
from .provenance import scope_for
from .urls import Observation, probe_url

_DEADLINE = TypeAdapter(AwareDatetime)


def _deadline(row: dict):
    preferred = next(iter(row["sources"]), {})
    raw = preferred.get("raw_record", {})
    value = raw.get("application_deadline") if isinstance(raw, dict) else None
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        return _DEADLINE.validate_python(value)
    except ValidationError:
        return None


def assess_stored(
    engine: Engine,
    opportunity_id: UUID,
    *,
    live: bool = False,
    probe: Callable[..., Observation] = probe_url,
) -> Assessment:
    rows = search(
        engine,
        DiscoveryQuery(india_only=False, opportunity_id=opportunity_id, limit=1),
        status="all",
        include_raw=True,
    )
    if not rows:
        raise LookupError("Opportunity was not found in the catalogue.")
    item = TrustInput.model_validate(
        rows[0] | {"application_deadline": _deadline(rows[0])}
    )
    catalogue = [
        TrustInput.model_validate(row)
        for row in search(
            engine, DiscoveryQuery(india_only=False, limit=0), status="all"
        )
    ]
    duplicates = duplicate_index(catalogue).get(item.id, ())
    scope = scope_for(item)
    application = None
    career = None
    if live:
        if item.application_url and scope.matches(item.application_url):
            application = probe(
                item.application_url, scope.allowed_hosts, url_allowed=scope.matches
            )
        elif item.application_url:
            application = Observation(
                diagnostic="The application origin has no corroborated scope for live access."
            )
        if scope.employer:
            ref = scope.employer.link_evidence_url or scope.employer.careers_url
            career = probe(ref, scope.official_hosts, read_html=True)
    return assess(
        item, duplicates=duplicates, application_probe=application, career_probe=career
    )
