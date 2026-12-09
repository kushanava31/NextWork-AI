"""Join observed market demand with the user's evidence state."""

from uuid import UUID

from sqlalchemy import Engine

from nextmove_ai.profile.models import EvidenceKind, ReviewState
from nextmove_ai.profile.service import get_profile

from .market import market_report
from .models import Filters, GapState, GrowthReport, SkillGap
from .projects import recommend_projects

_SUPPORTED = {EvidenceKind.PROJECT, EvidenceKind.RESEARCH, EvidenceKind.ASSESSMENT}


def analyze_growth(
    engine: Engine,
    role: str,
    *,
    user_id: UUID | None = None,
    filters: Filters | None = None,
    sample_limit: int = 60,
    min_sample: int = 10,
    early_career_only: bool = False,
) -> GrowthReport:
    profile = get_profile(engine, user_id) if user_id else None
    market = market_report(
        engine,
        role,
        filters=filters,
        limit=sample_limit,
        min_sample=min_sample,
        early_career_only=early_career_only,
    )
    if profile is None:
        return GrowthReport(market=market)
    by_key = {item.key: item.evidence for item in profile.skills}
    required = {item.skill: item.postings for item in market.required_skills}
    preferred = {item.skill: item.postings for item in market.preferred_skills}
    keys = sorted(
        required.keys() | preferred.keys(),
        key=lambda key: (-required.get(key, 0), -preferred.get(key, 0), key),
    )
    gaps = []
    for key in keys:
        evidence = by_key.get(key, ())
        supported = any(
            item.state == ReviewState.ACCEPTED and item.kind in _SUPPORTED
            for item in evidence
        )
        state = (
            GapState.SUPPORTED
            if supported
            else GapState.INSUFFICIENT
            if evidence
            else GapState.MISSING
        )
        gaps.append(
            SkillGap(
                skill=key,
                state=state,
                required_postings=required.get(key, 0),
                preferred_postings=preferred.get(key, 0),
                observations=tuple(
                    sorted({f"{item.kind}: {item.state}" for item in evidence})
                ),
            )
        )
    results = tuple(gaps)
    return GrowthReport(
        user_id=user_id,
        market=market,
        gaps=results,
        projects=recommend_projects(market, results),
    )
