"""Dependency injection, rate limits and the public error envelope."""

import os
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Query, Request, Security
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import Engine, case
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .schema import AccessToken, RateCounter
from .tokens import authenticate

_bearer = HTTPBearer(auto_error=False)


class APIError(Exception):
    def __init__(
        self, status: int, code: str, message: str, *, headers: dict | None = None
    ):
        super().__init__(message)
        self.status, self.code, self.headers = status, code, headers


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorBody


def error_response(request: Request, error: APIError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status,
        content={
            "error": {
                "code": error.code,
                "message": str(error),
                "request_id": request.state.request_id,
            }
        },
        headers=error.headers,
    )


def engine_for(request: Request) -> Engine:
    return request.app.state.engine


Database = Annotated[Engine, Depends(engine_for)]


def counter_key(key: str) -> str:
    return sha256(key.encode()).hexdigest()


def configured_limit(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if not 1 <= value <= 100_000:
        raise ValueError(f"{name} must be between 1 and 100000.")
    return value


BETA_LIMITS = {"agent": 5, "uploads": 5, "exports": 2, "feedback": 5}


def daily_quota(engine: Engine, owner: UUID, action: str) -> None:
    limit = configured_limit(
        f"NEXTMOVE_BETA_DAILY_{action.upper()}", BETA_LIMITS[action]
    )
    enforce_limit(engine, f"daily:{action}:{owner}", limit, seconds=86_400)


def enforce_limit(engine: Engine, key: str, limit: int, *, seconds: int = 60) -> None:
    now = int(datetime.now(UTC).timestamp())
    bucket = now // seconds
    statement = insert(RateCounter).values(
        key=counter_key(key),
        bucket=bucket,
        count=1,
    )
    with Session(engine) as session, session.begin():
        count = session.scalar(
            statement.on_conflict_do_update(
                index_elements=[RateCounter.key],
                set_={
                    "bucket": case(
                        (RateCounter.bucket < bucket, bucket), else_=RateCounter.bucket
                    ),
                    "count": case(
                        (RateCounter.bucket < bucket, 1), else_=RateCounter.count + 1
                    ),
                },
            ).returning(RateCounter.count)
        )
    if count > limit:
        raise APIError(
            429,
            "rate_limited" if seconds == 60 else "daily_quota_reached",
            "Request limit reached."
            if seconds == 60
            else "Daily beta usage limit reached.",
            headers={"Retry-After": str(seconds - now % seconds)},
        )


def principal(
    request: Request,
    engine: Database,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_bearer)],
) -> AccessToken:
    session = authenticate(engine, credentials.credentials) if credentials else None
    if session is None:
        raise APIError(
            401,
            "authentication_required",
            "A valid bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    enforce_limit(engine, f"user:{session.user_id}", request.app.state.user_limit)
    return session


Principal = Annotated[AccessToken, Depends(principal)]


class Paging(BaseModel):
    limit: Annotated[int, Query(ge=1, le=50)] = 20
    offset: Annotated[int, Query(ge=0, le=10000)] = 0


Pagination = Annotated[Paging, Query()]


class Page[T](BaseModel):
    items: list[T]
    next_offset: int | None


def page[T](rows: list[T] | tuple[T, ...], paging: Paging) -> Page[T]:
    next_offset = paging.offset + paging.limit
    return Page(
        items=list(rows[: paging.limit]),
        next_offset=next_offset
        if len(rows) > paging.limit and next_offset <= 10000
        else None,
    )
