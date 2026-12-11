"""Permission-gated intake for official programme announcements."""

from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    model_validator,
)
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from nextmove_ai.discovery.geography import india_scope
from nextmove_ai.discovery.models import (
    IndiaLocation,
    Location,
    NonEmpty,
    Slug,
    WorkMode,
)
from nextmove_ai.storage.database import lock_writes
from nextmove_ai.trust.urls import parse_https

from .access import expiry, written_permission
from .schema import Programme, SourceCandidate, SourceEvent, SourcePermission

PROGRAMME_PROVIDER = "official-programme"


class ProgrammeSourceReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: Slug = Field(max_length=64)
    organizer: NonEmpty = Field(max_length=150)
    official_url: HttpUrl
    identity_reference: NonEmpty = Field(max_length=500)

    @model_validator(mode="after")
    def check_origin(self):
        parse_https(str(self.official_url))
        return self


ProgrammeCategory = Literal[
    "research-internship",
    "hackathon",
    "technical-competition",
    "fellowship",
    "open-source",
    "apprenticeship",
    "graduate-program",
    "off-campus",
    "startup",
]


class ProgramIntake(BaseModel):
    """A programme call has its own schedule and stages, independent of a job."""

    model_config = ConfigDict(extra="forbid")

    title: NonEmpty = Field(max_length=200)
    category: ProgrammeCategory
    organizer: NonEmpty = Field(max_length=150)
    application_url: HttpUrl
    eligibility: tuple[NonEmpty, ...] = Field(default=(), max_length=20)
    deadline: date | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    department: str | None = Field(default=None, max_length=150)
    venue: str | None = Field(default=None, max_length=200)
    team_size: str | None = Field(default=None, max_length=80)
    themes: tuple[NonEmpty, ...] = Field(default=(), max_length=15)
    required_skills: tuple[NonEmpty, ...] = Field(default=(), max_length=30)
    contribution_requirements: tuple[NonEmpty, ...] = Field(default=(), max_length=15)
    required_documents: tuple[NonEmpty, ...] = Field(default=(), max_length=15)
    stipend: str | None = Field(default=None, max_length=180)
    prizes: str | None = Field(default=None, max_length=180)
    duration_weeks: int | None = Field(default=None, ge=1, le=260)
    stages: tuple[NonEmpty, ...] = Field(default=(), max_length=15)
    locations: tuple[Location, ...] = Field(default=(), max_length=15)
    work_mode: WorkMode = WorkMode.UNKNOWN


class ProgrammeRecord(ProgramIntake):
    external_id: Slug = Field(max_length=120)
    source_url: HttpUrl
    observed_at: AwareDatetime

    @model_validator(mode="after")
    def check_urls(self):
        parse_https(str(self.source_url))
        parse_https(str(self.application_url))
        return self


class ProgrammeBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    records: tuple[ProgrammeRecord, ...] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_records(self):
        if len({record.external_id for record in self.records}) != len(self.records):
            raise ValueError("Programme identifiers must be unique within the batch.")
        return self


class ProgrammeView(ProgramIntake):
    source_key: str
    external_id: str
    source_url: HttpUrl
    observed_at: AwareDatetime


def review_programme_source(
    engine: Engine, body: ProgrammeSourceReview, actor: UUID
) -> str:
    """Store human-reviewed producer identity separately from publication rights."""
    now = datetime.now(UTC)
    key = f"programme-{body.key.lower()}"
    domain = parse_https(str(body.official_url)).hostname.removeprefix("www.")
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        existing = session.get(SourceCandidate, key)
        if existing:
            if (
                existing.provider != PROGRAMME_PROVIDER
                or existing.official_domain != domain
                or existing.board["company"] != body.organizer
            ):
                raise ValueError("This source key belongs to a different organizer.")
            return key
        session.add(
            SourceCandidate(
                key=key,
                employer_key=key,
                official_domain=domain,
                career_url=str(body.official_url),
                provider=PROGRAMME_PROVIDER,
                region="global",
                slug=key,
                board={"company": body.organizer},
                discovered_at=now,
                verified_at=now,
                state="verified",
                evidence={
                    "identity_reference": body.identity_reference,
                    "verification_method": "operator-reviewed organizer identity",
                },
            )
        )
        session.flush()
        session.add(
            SourceEvent(
                candidate_key=key,
                occurred_at=now,
                kind="programme_review",
                evidence={"actor": str(actor), "reference": body.identity_reference},
            )
        )
    return key


def ingest_programmes(
    engine: Engine, key: str, batch: ProgrammeBatch, actor: UUID
) -> int:
    """Load a reviewed manual/export batch without issuing requests to any URL."""
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        candidate = session.get(SourceCandidate, key)
        if not candidate or candidate.provider != PROGRAMME_PROVIDER:
            raise LookupError("Unknown programme source.")
        permission = written_permission(session, candidate, now)
        if not permission:
            raise ValueError("A current written programme grant is required.")
        last = session.scalar(
            select(func.max(SourceEvent.occurred_at)).where(
                SourceEvent.candidate_key == key,
                SourceEvent.kind == "programme_ingestion",
            )
        )
        records = []
        for item in batch.records:
            if parse_https(str(item.source_url)).hostname not in {
                candidate.official_domain,
                f"www.{candidate.official_domain}",
            }:
                raise ValueError(
                    "Programme announcements must cite the reviewed organizer domain."
                )
            if item.organizer != candidate.board["company"]:
                raise ValueError(
                    "Programme organizer does not match the reviewed source."
                )
            cutoff = expiry(permission, item.observed_at)
            if item.observed_at > now or cutoff <= now:
                raise ValueError(
                    "Programme evidence timestamp is outside the permitted retention window."
                )
            current = session.get(Programme, (key, item.external_id))
            if current and current.observed_at >= item.observed_at:
                continue
            records.append((item, current, cutoff))
        if not records:
            return 0
        if last and now - last < timedelta(minutes=permission.refresh_minutes):
            raise ValueError("This source is inside its agreed refresh interval.")

        for item, current, cutoff in records:
            optional = {
                "eligibility": item.eligibility
                if "eligibility" in permission.fields
                else (),
                "deadline": item.deadline
                if "programme_schedule" in permission.fields
                else None,
                "duration_weeks": item.duration_weeks
                if "programme_schedule" in permission.fields
                else None,
                "stages": item.stages
                if "application_stages" in permission.fields
                else (),
            }
            for field in ("starts_on", "ends_on"):
                if "programme_schedule" not in permission.fields:
                    optional[field] = None
            for field in (
                "department",
                "venue",
                "team_size",
                "themes",
                "required_skills",
                "contribution_requirements",
                "required_documents",
            ):
                if "programme_details" not in permission.fields:
                    optional[field] = ProgramIntake.model_fields[field].default
            if "compensation" not in permission.fields:
                optional.update(stipend=None, prizes=None)
            stored = ProgrammeView.model_validate(
                item.model_dump() | optional | {"source_key": key}
            )
            places, _ = india_scope(item.locations, item.work_mode, None)
            row = current or Programme(candidate_key=key, external_id=item.external_id)
            row.category = item.category
            row.india_locations = list(places)
            row.observed_at, row.retain_until = item.observed_at, cutoff
            row.deadline = stored.deadline
            row.payload = stored.model_dump(mode="json")
            session.add(row)
        session.add(
            SourceEvent(
                candidate_key=key,
                occurred_at=now,
                kind="programme_ingestion",
                evidence={"actor": str(actor), "records": len(records)},
            )
        )
        return len(records)


def visible_programmes():
    from zoneinfo import ZoneInfo

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    return (
        select(Programme)
        .join(SourceCandidate, SourceCandidate.key == Programme.candidate_key)
        .join(
            SourcePermission, SourcePermission.candidate_key == Programme.candidate_key
        )
        .where(
            SourceCandidate.verified_at.is_not(None),
            SourcePermission.status == "authorized",
            SourcePermission.expires_at > func.now(),
            SourcePermission.policy["catalogue_display"].as_boolean().is_(True),
            SourcePermission.policy["commercial_display"].as_boolean().is_(True),
            Programme.retain_until > func.now(),
            (Programme.deadline.is_(None) | (Programme.deadline >= today)),
        )
    )


def search_programmes(
    engine: Engine,
    *,
    category: str | None = None,
    location: IndiaLocation | None = None,
    india_only: bool = True,
    limit: int = 21,
    offset: int = 0,
) -> list[ProgrammeView]:
    statement = visible_programmes().with_only_columns(Programme.payload)
    if category:
        statement = statement.where(Programme.category == category)
    if location:
        statement = statement.where(Programme.india_locations.contains([location]))
    elif india_only:
        statement = statement.where(func.cardinality(Programme.india_locations) > 0)
    statement = (
        statement.order_by(
            Programme.deadline.asc().nulls_last(),
            Programme.observed_at.desc(),
            Programme.candidate_key,
            Programme.external_id,
        )
        .limit(limit)
        .offset(offset)
    )
    with Session(engine) as session:
        return [
            ProgrammeView.model_validate(payload)
            for payload in session.scalars(statement)
        ]


def programme_counts(session: Session) -> tuple[int, int, dict[str, int]]:
    counts = session.execute(
        visible_programmes()
        .with_only_columns(
            Programme.category,
            func.count(),
            func.count().filter(func.cardinality(Programme.india_locations) > 0),
        )
        .group_by(Programme.category)
    ).all()
    return (
        sum(row[1] for row in counts),
        sum(row[2] for row in counts),
        {row[0]: row[1] for row in counts},
    )
