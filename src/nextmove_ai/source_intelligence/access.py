"""Catalogue access, data projection and grant checks shared by ingestion and reads."""

import os
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from nextmove_ai.discovery.categories import ListingRequirements, category
from nextmove_ai.discovery.classification import classify
from nextmove_ai.discovery.geography import india_scope
from nextmove_ai.discovery.models import Opportunity, SourcePosting
from nextmove_ai.storage.schema import OpportunitySourceRow

from .models import PermissionDecision
from .schema import SourceCandidate, SourcePermission


def policy_required() -> bool:
    return os.getenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def visible_source(*, indexing: bool = False):
    now = func.now()
    grant = (
        select(1)
        .select_from(SourceCandidate)
        .join(SourcePermission, SourcePermission.candidate_key == SourceCandidate.key)
        .where(
            SourceCandidate.board_id == OpportunitySourceRow.board_id,
            SourceCandidate.verified_at.is_not(None),
            SourcePermission.status == "authorized",
            SourcePermission.expires_at > now,
            SourcePermission.policy["catalogue_display"].as_boolean().is_(True),
        )
        .correlate(OpportunitySourceRow)
    )
    if indexing:
        grant = grant.where(
            SourcePermission.policy["local_index"].as_boolean().is_(True)
        )
    if policy_required():
        grant = grant.where(
            SourcePermission.policy["commercial_display"].as_boolean().is_(True)
        )
    managed = and_(exists(grant), OpportunitySourceRow.retain_until > now)
    if policy_required():
        return managed
    unmanaged = ~exists(
        select(1)
        .select_from(SourceCandidate)
        .where(SourceCandidate.board_id == OpportunitySourceRow.board_id)
        .correlate(OpportunitySourceRow)
    )
    return or_(managed, unmanaged)


def grant_for(
    session: Session, board_id: int, now: datetime
) -> tuple[bool, PermissionDecision | None]:
    candidate = session.scalar(
        select(SourceCandidate).where(SourceCandidate.board_id == board_id)
    )
    if not candidate:
        return not policy_required(), None
    policy = written_permission(session, candidate, now)
    return policy is not None, policy


def written_permission(
    session: Session, candidate: SourceCandidate, now: datetime
) -> PermissionDecision | None:
    permission = session.get(SourcePermission, candidate.key)
    if not (candidate.verified_at and permission and permission.status == "authorized"):
        return None
    decision = PermissionDecision.model_validate(permission.policy)
    allowed = bool(
        decision.expires_at
        and decision.expires_at > now
        and decision.catalogue_display
        and (
            not policy_required()
            and candidate.board_id is not None
            or decision.commercial_display
        )
    )
    return decision if allowed else None


def project_posting(
    posting: SourcePosting, permission: PermissionDecision
) -> SourcePosting:
    return posting.model_copy(
        update={
            "description": posting.description
            if "description" in permission.fields
            else None,
            "compensation": posting.compensation
            if "compensation" in permission.fields
            else (),
            "eligibility": posting.eligibility
            if "eligibility" in permission.fields
            else (),
            "published_at": posting.published_at
            if "published_at" in permission.fields
            else None,
        }
    )


def redact(posting: Opportunity, policy: PermissionDecision) -> Opportunity:
    description = posting.description if "description" in policy.fields else None
    evidence_text = description if policy.local_index else None
    eligibility = (
        posting.eligibility_requirements if "eligibility" in policy.fields else ()
    )
    compensation = posting.compensation if "compensation" in policy.fields else ()
    stage = classify(posting.title, posting.employment_type, evidence_text, eligibility)
    scope, _ = india_scope(posting.locations, posting.work_mode, evidence_text)
    return posting.model_copy(
        update={
            "description": description,
            "category": category(
                posting.title,
                stage.stage,
                stage.fresher_eligible,
                evidence_text,
                positive_pay=any(
                    item.minimum is not None and item.minimum > 0
                    for item in compensation
                ),
            ),
            "structured_requirements": posting.structured_requirements
            if "eligibility" in policy.fields
            else ListingRequirements(),
            "compensation": compensation,
            "eligibility_requirements": eligibility,
            "required_experience": posting.required_experience
            if "eligibility" in policy.fields
            else None,
            "published_at": posting.published_at
            if "published_at" in policy.fields
            else None,
            "remote_india_evidence": None,
            "classification_evidence": (),
            "career_stage": stage.stage,
            "fresher_eligible": stage.fresher_eligible,
            "india_locations": scope,
        }
    )


def expiry(policy: PermissionDecision, now: datetime) -> datetime:
    return min(
        now + timedelta(days=policy.retention_days),
        policy.expires_at or datetime.now(UTC),
    )


def visible_recommendations(executor, entries: list[dict]) -> list[dict]:
    """Recheck the exact attributed source behind cached listing metadata."""
    keys = []
    for entry in entries:
        try:
            key = (UUID(entry["opportunity_id"]), entry["source_url"])
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        if key[1]:
            keys.append((key, entry))
    if not keys:
        return []
    allowed = set(
        executor.execute(
            select(
                OpportunitySourceRow.opportunity_id, OpportunitySourceRow.source_url
            ).where(
                OpportunitySourceRow.opportunity_id.in_({key[0] for key, _ in keys}),
                OpportunitySourceRow.available.is_(True),
                visible_source(),
            )
        )
    )
    return [entry for key, entry in keys if key in allowed]


def visible_briefing(executor, payload: dict) -> dict:
    return {
        **payload,
        "recommendations": visible_recommendations(
            executor, payload.get("recommendations", [])
        ),
    }
