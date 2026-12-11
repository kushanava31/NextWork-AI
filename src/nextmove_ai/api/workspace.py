"""Owner-scoped workspace state and deterministic preparation services."""

import os
import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Response
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    ValidationError,
    field_validator,
)
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.agent.previews import Preparation, prepare_read_only
from nextmove_ai.applications.models import ApplicationError
from nextmove_ai.applications.store import owned
from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.profile.github import GitHubClient
from nextmove_ai.profile.models import DocumentView, RepositoryRef
from nextmove_ai.profile.service import get_document, get_profile, ingest_github
from nextmove_ai.recommendations.schema import CareerFeedback
from nextmove_ai.source_intelligence.programmes import search_programmes
from nextmove_ai.storage.queries import search

from .common import APIError, Database, Principal, daily_quota
from .schema import WorkspaceItem

router = APIRouter(prefix="/workspace", tags=["Workspace"])
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]
Key = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
Kind = Literal["preferences", "calendar", "resume", "interview", "message"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Preferences(Record):
    saved_searches: tuple[str, ...] = Field(default=(), max_length=50)
    last_search: str | None = None
    milestones: tuple[Text, ...] = Field(default=(), max_length=200)
    onboarding: Literal[
        "profile",
        "resume",
        "career-goals",
        "preferences",
        "projects",
        "integrations",
        "review",
        "done",
    ] = "profile"
    application_status: Literal[
        "all",
        "manual",
        "reported",
        "paused",
        "preview",
        "approved",
        "submitting",
        "submitted",
        "unknown",
    ] = "all"
    notifications: Literal["all", "important", "mute"] = "all"
    quiet_start: int = Field(default=22, ge=0, le=23)
    quiet_end: int = Field(default=8, ge=0, le=23)
    conversation_mode: Literal["local", "model"] = "local"

    @field_validator("saved_searches", "last_search")
    @classmethod
    def paths(cls, value):
        for path in value if isinstance(value, tuple) else (value,) if value else ():
            if len(path) > 600 or any(ord(char) < 32 for char in path):
                raise ValueError("Search must be an internal discovery path.")
            parsed = urlsplit(path)
            if (
                parsed.scheme
                or parsed.netloc
                or parsed.fragment
                or not re.fullmatch(r"/app/discover(?:/[a-z-]{1,30})?", parsed.path)
            ):
                raise ValueError("Search must be an internal discovery path.")
            if len(parse_qsl(parsed.query, max_num_fields=20)) > 20:
                raise ValueError("Search contains too many filters.")
        return value


class CalendarEntry(Record):
    title: Text
    starts_at: AwareDatetime
    category: Literal["deadline", "assessment", "interview", "follow-up", "learning"]
    confirmed: bool = False
    notes: str = Field(default="", max_length=1000)


class ResumeDraft(Record):
    title: Text
    body: str = Field(min_length=1, max_length=20_000)
    original_id: UUID | None = None
    opportunity_id: UUID | None = None


class InterviewPractice(Record):
    opportunity_id: UUID
    prompt: Text
    answer: str = Field(min_length=1, max_length=4_000)


class MessageDraft(Record):
    application_id: UUID
    purpose: Literal[
        "follow-up", "inquiry", "referral", "interview-confirmation", "thank-you"
    ]
    body: str = Field(min_length=1, max_length=4_000)


MODELS = {
    "preferences": Preferences,
    "calendar": CalendarEntry,
    "resume": ResumeDraft,
    "interview": InterviewPractice,
    "message": MessageDraft,
}


class Item(BaseModel):
    key: str
    data: dict
    updated_at: datetime


def _write(session: Session, owner: UUID, kind: str, key: str, data: dict) -> None:
    statement = insert(WorkspaceItem).values(
        user_id=owner, kind=kind, key=key, data=data, updated_at=datetime.now(UTC)
    )
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["user_id", "kind", "key"],
            set_={
                "data": statement.excluded.data
                if kind != "preferences"
                else WorkspaceItem.data.op("||")(statement.excluded.data),
                "updated_at": statement.excluded.updated_at,
            },
        )
    )


@router.get("/items/{kind}")
def items(kind: Kind, engine: Database, account: Principal) -> list[Item]:
    with Session(engine) as session:
        rows = session.scalars(
            select(WorkspaceItem)
            .where(WorkspaceItem.user_id == account.user_id, WorkspaceItem.kind == kind)
            .order_by(WorkspaceItem.updated_at.desc(), WorkspaceItem.key)
            .limit(100)
        )
        return [
            Item(key=row.key, data=row.data, updated_at=row.updated_at) for row in rows
        ]


@router.put("/items/{kind}/{key}", status_code=204)
def save_item(
    kind: Kind, key: Key, data: dict, engine: Database, account: Principal
) -> Response:
    try:
        entry = MODELS[kind].model_validate(data)
    except ValidationError:
        raise APIError(
            422, "invalid_workspace_item", "Review the fields for this workspace item."
        ) from None
    if isinstance(entry, ResumeDraft) and entry.original_id:
        get_document(engine, account.user_id, entry.original_id)
    if isinstance(entry, MessageDraft):
        with owned(engine, account.user_id, entry.application_id):
            pass
    if isinstance(entry, (ResumeDraft, InterviewPractice)) and entry.opportunity_id:
        prepare_read_only(engine, account.user_id, entry.opportunity_id, interview=True)
    if kind == "preferences" and key != "main":
        raise APIError(422, "invalid_workspace_key", "Use the main preferences record.")
    with Session(engine) as session, session.begin():
        _write(
            session,
            account.user_id,
            kind,
            key,
            entry.model_dump(mode="json", exclude_unset=kind == "preferences"),
        )
    return Response(status_code=204)


@router.delete("/items/{kind}/{key}", status_code=204)
def remove(kind: Kind, key: Key, engine: Database, account: Principal) -> Response:
    with Session(engine) as session, session.begin():
        session.execute(
            delete(WorkspaceItem).where(
                WorkspaceItem.user_id == account.user_id,
                WorkspaceItem.kind == kind,
                WorkspaceItem.key == key,
            )
        )
    return Response(status_code=204)


class LegacyImport(Record):
    saved: tuple[UUID, ...] = Field(default=(), max_length=50)
    preferences: Preferences


@router.post("/import", status_code=204)
def import_device(body: LegacyImport, engine: Database, account: Principal) -> Response:
    with Session(engine) as session, session.begin():
        exists = session.get(WorkspaceItem, (account.user_id, "preferences", "main"))
        data = body.preferences.model_dump(mode="json", exclude_unset=True)
        # Existing account preferences win if an import is repeated or performed on another device.
        statement = insert(WorkspaceItem).values(
            user_id=account.user_id,
            kind="preferences",
            key="main",
            data=(data | exists.data) if exists else data,
            updated_at=datetime.now(UTC),
        )
        session.execute(
            statement.on_conflict_do_update(
                index_elements=["user_id", "kind", "key"],
                set_={"data": statement.excluded.data.op("||")(WorkspaceItem.data)},
            )
        )
    if body.saved:
        rows = search(
            engine,
            DiscoveryQuery(india_only=False, opportunity_ids=body.saved, limit=50),
            status="all",
            display=True,
        )
        now = datetime.now(UTC)
        with Session(engine) as session, session.begin():
            for row in rows:
                cache = insert(CareerFeedback).values(
                    user_id=account.user_id,
                    kind="opportunity",
                    target=str(row["id"]),
                    payload={"saved": True},
                    provenance="device-import",
                    created_at=now,
                    updated_at=now,
                )
                session.execute(
                    cache.on_conflict_do_update(
                        index_elements=["user_id", "kind", "target"],
                        set_={
                            "payload": cache.excluded.payload.op("||")(
                                CareerFeedback.payload
                            )
                        },
                        where=~CareerFeedback.payload.has_key("saved"),
                    )
                )
    return Response(status_code=204)


@router.get("/interview/{opportunity_id}")
def interview(
    opportunity_id: UUID, engine: Database, account: Principal
) -> Preparation:
    return prepare_read_only(engine, account.user_id, opportunity_id, interview=True)


class DraftText(BaseModel):
    subject: str
    body: str


@router.get("/communication/{application_id}")
def communication(
    application_id: UUID,
    purpose: Literal[
        "follow-up", "inquiry", "referral", "interview-confirmation", "thank-you"
    ],
    engine: Database,
    account: Principal,
) -> DraftText:
    with owned(engine, account.user_id, application_id) as (_, row):
        title = row.preview["target"]["job_title"]
        company = row.preview["target"]["employer"]
        if row.mode != "manual":
            raise ApplicationError(
                "application_not_found", "The application is unavailable."
            )
    statements = {
        "follow-up": "Could you share any update on the hiring timeline?",
        "inquiry": "Could you share the application process and eligibility details?",
        "referral": "If your policy permits referrals, could you share the appropriate process?",
        "interview-confirmation": "Could you confirm the interview time, time zone and format?",
        "thank-you": "Thank you for your time and for sharing details about the role.",
    }
    name = get_profile(engine, account.user_id).information.name
    return DraftText(
        subject=f"{title} application inquiry",
        body=f"Hello {company} recruiting team,\n\nI’m writing about the {title} role. {statements[purpose]}\n\nRegards{chr(10) + name if name else ''}",
    )


@router.get("/deadlines")
def deadlines(engine: Database, _account: Principal):
    return [item for item in search_programmes(engine, limit=100) if item.deadline]


@router.get("/resume/{opportunity_id}")
def resume_guidance(
    opportunity_id: UUID, engine: Database, account: Principal
) -> Preparation:
    return prepare_read_only(engine, account.user_id, opportunity_id, interview=False)


class RepositoryImport(Record):
    owner: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}$")
    repository: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}$")
    token: SecretStr = Field(min_length=16, max_length=300)


@router.post("/github/import")
def github_import(
    body: RepositoryImport, engine: Database, account: Principal
) -> DocumentView:
    if os.getenv("NEXTMOVE_GITHUB_IMPORT_APPROVED") != "true":
        raise APIError(
            503,
            "github_approval_required",
            "Browser GitHub imports are awaiting operator approval.",
        )
    daily_quota(engine, account.user_id, "uploads")
    try:
        with httpx.Client(
            timeout=httpx.Timeout(12, connect=4), trust_env=False
        ) as client:
            return ingest_github(
                engine,
                account.user_id,
                GitHubClient(client, body.token.get_secret_value()),
                RepositoryRef(owner=body.owner, repository=body.repository),
            )
    except (ValueError, httpx.RequestError):
        raise APIError(
            422,
            "github_import_failed",
            "Verify the selected repository and its read permissions.",
        ) from None
