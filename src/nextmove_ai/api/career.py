"""Opportunity search, ranking, trust and career intelligence."""

import os
from functools import cache
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import Field

from nextmove_ai.applications.store import owned
from nextmove_ai.discovery.categories import Category
from nextmove_ai.discovery.models import IndiaLocation
from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.growth.market import market_report
from nextmove_ai.growth.models import (
    Filters,
    GrowthReport,
    MarketReport,
    Retrieval,
    RetrievalMethod,
)
from nextmove_ai.growth.projects import has_project
from nextmove_ai.growth.retrieval import retrieve
from nextmove_ai.growth.service import analyze_growth
from nextmove_ai.mcp_server.models import (
    LearningPlan,
    OpportunityDetails,
    OpportunitySummary,
    Ranking,
    Stage,
)
from nextmove_ai.profile.graph import CareerGraph, evidence_graph
from nextmove_ai.profile.service import get_profile, list_documents
from nextmove_ai.recommendations import feedback
from nextmove_ai.recommendations.embeddings import MiniLM
from nextmove_ai.recommendations.models import Method
from nextmove_ai.recommendations.service import recommend
from nextmove_ai.source_intelligence.programmes import (
    ProgrammeCategory,
    ProgrammeView,
    search_programmes,
)
from nextmove_ai.storage.queries import search
from nextmove_ai.trust.models import Assessment
from nextmove_ai.trust.service import assess_stored

from .common import APIError, Database, Page, Pagination, Paging, Principal, page

router = APIRouter()
Role = Annotated[str, Query(min_length=1, max_length=120, pattern=r"\S")]


@cache
def _local_encoder() -> MiniLM:
    try:
        return MiniLM(local_files_only=True)
    except (ImportError, OSError, RuntimeError, ValueError):
        raise APIError(
            503, "semantic_unavailable", "The local embedding model is unavailable."
        ) from None


def _encoder(needed: bool) -> MiniLM | None:
    if not needed:
        return None
    if os.getenv("NEXTMOVE_API_SEMANTIC", "").lower() != "true":
        raise APIError(
            503,
            "semantic_unavailable",
            "Semantic inference is disabled for this server.",
        )
    return _local_encoder()


class SearchFilters(Paging):
    q: str | None = Field(default=None, min_length=1, max_length=120)
    stage: Stage | None = None
    location: list[IndiaLocation] = Field(default_factory=list, max_length=8)
    india_only: bool = True
    category: list[Category] = Field(default_factory=list, max_length=13)
    status: Literal["active", "unavailable", "all"] = "active"


class ProgrammeFilters(Paging):
    category: ProgrammeCategory | None = None
    location: IndiaLocation | None = None
    india_only: bool = True


@router.get("/programmes", tags=["Opportunities"])
def programmes(
    engine: Database, _account: Principal, filters: Annotated[ProgrammeFilters, Query()]
) -> Page[ProgrammeView]:
    rows = search_programmes(
        engine,
        category=filters.category,
        location=filters.location,
        india_only=filters.india_only,
        limit=filters.limit + 1,
        offset=filters.offset,
    )
    return page(rows, filters)


@router.get("/opportunities", tags=["Opportunities"])
def opportunities(
    engine: Database, _account: Principal, filters: Annotated[SearchFilters, Query()]
) -> Page[OpportunitySummary]:
    query = DiscoveryQuery(
        text=filters.q,
        stage=filters.stage,
        categories=tuple(filters.category),
        locations=tuple(filters.location),
        india_only=filters.india_only,
        limit=filters.limit + 1,
        offset=filters.offset,
    )
    rows = search(engine, query, status=filters.status)
    return page([OpportunitySummary.model_validate(row) for row in rows], filters)


@router.get("/opportunities/{opportunity_id}", tags=["Opportunities"])
def opportunity(
    opportunity_id: UUID, engine: Database, _account: Principal
) -> OpportunityDetails:
    rows = search(
        engine,
        DiscoveryQuery(india_only=False, opportunity_id=opportunity_id, limit=1),
        status="all",
        display=True,
    )
    if not rows:
        raise APIError(404, "not_found", "The requested resource is unavailable.")
    return OpportunityDetails.model_validate(rows[0])


@router.get("/opportunities/{opportunity_id}/trust", tags=["Trust"])
def trust(opportunity_id: UUID, engine: Database, _account: Principal) -> Assessment:
    try:
        return assess_stored(engine, opportunity_id)
    except LookupError:
        raise APIError(
            404, "not_found", "The requested resource is unavailable."
        ) from None


@router.get("/recommendations", tags=["Recommendations"])
def recommendations(
    engine: Database,
    account: Principal,
    method: Method = Method.KEYWORD,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    strict: bool = False,
    india_only: bool = True,
    opportunity_id: UUID | None = None,
    include_irrelevant: bool = False,
) -> Ranking:
    result = recommend(
        engine,
        account.user_id,
        method=method,
        limit=limit,
        strict=strict,
        india_only=india_only,
        embedder=_encoder(method in {Method.HYBRID, Method.SEMANTIC}),
        persist_embeddings=False,
        opportunity_ids=(opportunity_id,) if opportunity_id else None,
        exclude_irrelevant=opportunity_id is None and not include_irrelevant,
    )
    return Ranking.model_validate(
        result.model_dump()
        | {
            "excluded_count": len(result.excluded),
            "excluded": result.excluded[:limit],
        }
    )


@router.get("/career/market", tags=["Career intelligence"])
def market(
    engine: Database, _account: Principal, role: Role, early_career_only: bool = False
) -> MarketReport:
    return market_report(engine, role, early_career_only=early_career_only)


@router.get("/career/gaps", tags=["Career intelligence"])
def gaps(
    engine: Database, account: Principal, role: Role, early_career_only: bool = False
) -> GrowthReport:
    return analyze_growth(
        engine, role, user_id=account.user_id, early_career_only=early_career_only
    )


@router.get("/career/search", tags=["Career intelligence"])
def passages(
    engine: Database,
    _account: Principal,
    q: Annotated[str, Query(min_length=2, max_length=500)],
    location: IndiaLocation | None = None,
    method: RetrievalMethod = RetrievalMethod.KEYWORD,
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
) -> Retrieval:
    return retrieve(
        engine,
        q,
        filters=Filters(location=location),
        limit=limit,
        method=method,
        embedder=_encoder(method != RetrievalMethod.KEYWORD),
    )


@router.get("/learning-plan", tags=["Learning plans"])
def learning_plan(
    engine: Database, account: Principal, role: Role | None = None
) -> LearningPlan:
    selected = role or next(
        iter(get_profile(engine, account.user_id).preferences.target_roles), None
    )
    if selected is None:
        return LearningPlan(
            status="target_role_required",
            message="Supply a role or save a target role.",
        )
    return LearningPlan(
        status="ready", report=analyze_growth(engine, selected, user_id=account.user_id)
    )


@router.get("/career/evidence", tags=["Career intelligence"])
def career_evidence(
    engine: Database, account: Principal, role: Role | None = None
) -> CareerGraph:
    return evidence_graph(
        get_profile(engine, account.user_id),
        list_documents(engine, account.user_id, limit=100),
        analyze_growth(engine, role, user_id=account.user_id) if role else None,
    )


@router.get("/career/saved", tags=["Career intelligence"])
def saved_opportunities(
    engine: Database, account: Principal, paging: Pagination
) -> Page[UUID]:
    keys = feedback.opportunity_preferences(engine, account.user_id, field="saved")
    rows = (
        search(
            engine,
            DiscoveryQuery(india_only=False, opportunity_ids=keys, limit=0),
            status="all",
            display=True,
        )
        if keys
        else []
    )
    visible = {row["id"] for row in rows}
    ids = [key for key in keys if key in visible]
    return page(ids[paging.offset : paging.offset + paging.limit + 1], paging)


@router.get("/career/feedback/{kind}/{target}", tags=["Career intelligence"])
def feedback_item(
    kind: feedback.FeedbackKind, target: UUID, engine: Database, account: Principal
) -> feedback.FeedbackView | None:
    return feedback.item(engine, account.user_id, kind, target)


@router.patch(
    "/career/feedback/{kind}/{target}", status_code=204, tags=["Career intelligence"]
)
def update_feedback(
    kind: feedback.FeedbackKind,
    target: UUID,
    body: feedback.FeedbackPatch,
    engine: Database,
    account: Principal,
) -> Response:
    if kind == "opportunity":
        opportunity(target, engine, account)
    elif kind == "application":
        with owned(engine, account.user_id, target):
            pass
    elif not has_project(target):
        raise APIError(404, "not_found", "The requested resource is unavailable.")
    try:
        feedback.update(engine, account.user_id, kind, target, body)
    except ValueError as exc:
        raise APIError(422, "invalid_feedback", str(exc)) from None
    return Response(status_code=204)


@router.delete(
    "/career/feedback/{kind}/{target}", status_code=204, tags=["Career intelligence"]
)
def delete_feedback(
    kind: feedback.FeedbackKind, target: UUID, engine: Database, account: Principal
) -> Response:
    feedback.remove(engine, account.user_id, kind, target)
    return Response(status_code=204)
