"""Operator-only source administration. Credentials are never inferred from the client."""

import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from nextmove_ai.source_intelligence.models import (
    PermissionDecision,
    SourceCoverage,
    SourceRecord,
)
from nextmove_ai.source_intelligence.programmes import (
    ProgrammeBatch,
    ProgrammeSourceReview,
    ingest_programmes,
    review_programme_source,
)
from nextmove_ai.source_intelligence.registry import coverage, decide, source_records

from .common import APIError, Database, ErrorResponse, Principal

router = APIRouter(
    prefix="/source-admin",
    tags=["Source administration"],
    responses={403: {"model": ErrorResponse}},
)


def is_operator(user_id: UUID) -> bool:
    allowed = os.getenv("NEXTMOVE_SOURCE_OPERATOR_IDS", "").split(",")
    return str(user_id) in {value.strip() for value in allowed}


def operator(account: Principal) -> UUID:
    if not is_operator(account.user_id):
        raise APIError(
            403,
            "operator_required",
            "Source administration requires an operator account.",
        )
    return account.user_id


Operator = Annotated[UUID, Depends(operator)]


@router.get("/boards")
def boards(
    engine: Database,
    _operator: Operator,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[SourceRecord]:
    return [
        SourceRecord.model_validate(row)
        for row in source_records(engine, limit=limit, offset=offset)
    ]


@router.get("/coverage")
def metrics(engine: Database, _operator: Operator) -> SourceCoverage:
    return SourceCoverage.model_validate(coverage(engine))


@router.put("/boards/{key}/permission")
def permission(
    key: str, decision: PermissionDecision, engine: Database, actor: Operator
) -> dict:
    try:
        return decide(engine, key, decision, actor)
    except LookupError as exc:
        raise APIError(404, "source_not_found", str(exc)) from None
    except ValueError as exc:
        raise APIError(409, "invalid_source_decision", str(exc)) from None


class ProgrammeSourceKey(BaseModel):
    key: str


class ProgrammeIngestionResult(BaseModel):
    stored: int


@router.post("/programme-sources", status_code=201)
def review_programme(
    body: ProgrammeSourceReview, engine: Database, actor: Operator
) -> ProgrammeSourceKey:
    try:
        return ProgrammeSourceKey(key=review_programme_source(engine, body, actor))
    except ValueError as exc:
        raise APIError(409, "invalid_programme_source", str(exc)) from None


@router.post("/programme-sources/{key}/intake")
def programme_intake(
    key: str, body: ProgrammeBatch, engine: Database, actor: Operator
) -> ProgrammeIngestionResult:
    try:
        return ProgrammeIngestionResult(
            stored=ingest_programmes(engine, key, body, actor)
        )
    except LookupError as exc:
        raise APIError(404, "source_not_found", str(exc)) from None
    except ValueError as exc:
        raise APIError(409, "invalid_programme_intake", str(exc)) from None
