"""Rank the stored live catalogue for a reviewed professional profile."""

from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

import numpy as np
from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.profile.models import EvidenceKind, FactField, ProfileView, ReviewState
from nextmove_ai.profile.service import get_profile
from nextmove_ai.storage.queries import search

from .embeddings import DIMENSIONS, Embedder, MiniLM, VectorMatrix
from .feedback import opportunity_preferences
from .models import (
    Candidate,
    Listing,
    Method,
    ProjectEvidence,
    RecommendationBatch,
    Weights,
)
from .ranking import rank
from .schema import OpportunityEmbedding

_VERIFIABLE_KINDS = {
    EvidenceKind.PROJECT,
    EvidenceKind.RESEARCH,
    EvidenceKind.ASSESSMENT,
}


def candidate_from_profile(profile: ProfileView) -> Candidate:
    verified = set()
    reported = set()
    projects = []
    titles = {project.id: project.title for project in profile.projects}
    for skill in profile.skills:
        for item in skill.evidence:
            if item.state != ReviewState.ACCEPTED:
                continue
            if item.kind in _VERIFIABLE_KINDS:
                verified.add(skill.key)
            elif item.kind == EvidenceKind.SELF_REPORTED:
                reported.add(skill.key)
            if item.kind == EvidenceKind.PROJECT:
                provenance = item.provenance
                projects.append(
                    ProjectEvidence(
                        skill=skill.key,
                        project=titles.get(item.project_id, "Reviewed project"),
                        excerpt=provenance.quote,
                        source_url=provenance.url,
                        document_id=item.document_id,
                        line=provenance.line,
                        page=provenance.page,
                    )
                )

    return Candidate(
        verified_skills=verified,
        reported_skills=reported,
        projects=tuple(projects),
        education=profile.information.education,
        reviewed_certifications=tuple(
            record.fact.corrected_value or record.fact.original_value
            for record in profile.reviewed_facts
            if record.fact.field == FactField.CERTIFICATION
        ),
        work_authorized_countries=profile.information.work_authorized_countries,
        professional_experience_years=profile.information.professional_experience_years,
        preferences=profile.preferences,
    )


def cached_embeddings(
    engine: Engine,
    embedder: Embedder,
    listings: Sequence[Listing],
    texts: Sequence[str],
    *,
    persist: bool = True,
) -> VectorMatrix:
    """Reuse a listing vector only when both model revision and input text match."""
    desired = {
        listing.id: (sha256(text.encode("utf-8")).hexdigest(), text)
        for listing, text in zip(listings, texts, strict=True)
    }
    with Session(engine) as session:
        stored = session.execute(
            select(
                OpportunityEmbedding.opportunity_id,
                OpportunityEmbedding.text_digest,
                OpportunityEmbedding.embedding,
            ).where(
                OpportunityEmbedding.opportunity_id.in_(desired),
                OpportunityEmbedding.model_key == embedder.key,
            )
        )
        cached = {
            identifier: vector
            for identifier, digest, vector in stored
            if desired[identifier][0] == digest
        }

    missing = [identifier for identifier in desired if identifier not in cached]
    if missing:
        vectors = embedder.encode([desired[identifier][1] for identifier in missing])
        if (
            vectors.shape != (len(missing), DIMENSIONS)
            or not np.isfinite(vectors).all()
        ):
            raise ValueError(
                f"Listing embeddings must be finite {DIMENSIONS}-dimensional vectors."
            )
        cached.update(zip(missing, vectors, strict=True))
        if persist:
            now = datetime.now(UTC)
            payload = [
                {
                    "opportunity_id": identifier,
                    "model_key": embedder.key,
                    "text_digest": desired[identifier][0],
                    "embedding": cached[identifier],
                    "embedded_at": now,
                }
                for identifier in missing
            ]
            with Session(engine) as session, session.begin():
                statement = insert(OpportunityEmbedding)
                session.execute(
                    statement.on_conflict_do_update(
                        index_elements=[
                            OpportunityEmbedding.opportunity_id,
                            OpportunityEmbedding.model_key,
                        ],
                        set_={
                            "text_digest": statement.excluded.text_digest,
                            "embedding": statement.excluded.embedding,
                            "embedded_at": statement.excluded.embedded_at,
                        },
                        where=OpportunityEmbedding.text_digest
                        != statement.excluded.text_digest,
                    ),
                    payload,
                )
    if not listings:
        return np.empty((0, DIMENSIONS), dtype=np.float32)
    return np.stack([cached[listing.id] for listing in listings]).astype(np.float32)


def recommend(
    engine: Engine,
    user_id: UUID,
    *,
    method: Method = Method.KEYWORD,
    limit: int = 10,
    strict: bool = False,
    weights: Weights | None = None,
    embedder: Embedder | None = None,
    persist_embeddings: bool = True,
    opportunity_ids: tuple[UUID, ...] | None = None,
    india_only: bool = False,
    exclude_irrelevant: bool = True,
) -> RecommendationBatch:
    """Read a user's reviewed profile and rank active, real catalogued opportunities."""
    profile = get_profile(engine, user_id)
    candidate = candidate_from_profile(profile)
    dismissed = (
        set(opportunity_preferences(engine, user_id, field="irrelevant"))
        if exclude_irrelevant and opportunity_ids is None
        else set()
    )
    listings = [
        Listing.model_validate(row)
        for row in search(
            engine,
            DiscoveryQuery(
                india_only=india_only, limit=0, opportunity_ids=opportunity_ids
            ),
            status="active",
        )
        if row["id"] not in dismissed
    ]
    method = Method(method)
    lookup = None
    if method in {Method.HYBRID, Method.SEMANTIC}:
        model = embedder or MiniLM()
        embedder = model

        def lookup(rows: Sequence[Listing], texts: Sequence[str]) -> VectorMatrix:
            return cached_embeddings(
                engine, model, rows, texts, persist=persist_embeddings
            )

    return rank(
        candidate,
        listings,
        method=method,
        limit=limit,
        strict=strict,
        weights=weights,
        embedder=embedder,
        lookup_embeddings=lookup,
    )
