"""Transactional, owner-scoped state changes for exact application previews."""

import json
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import Engine, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .models import Application, ApplicationError, HistoryEntry, Preview, State
from .schema import ApplicationEvent, ApplicationRow

_LOCKED = {State.REPORTED, State.SUBMITTING, State.SUBMITTED, State.UNKNOWN}


def preview_digest(preview: Preview) -> str:
    canonical = json.dumps(
        preview.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    return sha256(canonical.encode()).hexdigest()


def view(row: ApplicationRow) -> Application:
    return Application(
        id=row.id,
        state=row.state,
        digest=row.digest,
        preview=Preview.model_validate(row.preview),
        approved_at=row.approved_at,
        updated_at=row.updated_at,
        receipt=row.receipt,
        issue=row.issue,
    )


def _event(session: Session, row: ApplicationRow) -> None:
    session.add(
        ApplicationEvent(
            application_id=row.id,
            state=row.state,
            digest=row.digest,
            issue=row.issue,
            recorded_at=row.updated_at,
        )
    )


def save_preview(
    engine: Engine, user_id: UUID, preview: Preview, state: State
) -> Application:
    target = preview.target
    values = {
        "state": state,
        "digest": preview_digest(preview),
        "preview": preview.model_dump(mode="json"),
        "updated_at": datetime.now(UTC),
        "issue": preview.issues[0] if preview.issues else None,
    }
    with Session(engine) as session, session.begin():
        identifier = session.scalar(
            insert(ApplicationRow)
            .values(
                id=uuid4(),
                user_id=user_id,
                opportunity_id=target.opportunity_id,
                mode=target.mode,
                posting_key=target.posting_key,
                **values,
            )
            .on_conflict_do_nothing()
            .returning(ApplicationRow.id)
        )
        if identifier:
            row = session.get_one(ApplicationRow, identifier)
        else:
            matching = session.scalars(
                select(ApplicationRow)
                .where(
                    ApplicationRow.user_id == user_id,
                    ApplicationRow.mode == target.mode,
                    or_(
                        ApplicationRow.opportunity_id == target.opportunity_id,
                        ApplicationRow.posting_key == target.posting_key,
                    ),
                )
                .with_for_update()
            ).all()
            if (
                len(matching) != 1
                or matching[0].opportunity_id != target.opportunity_id
            ):
                raise ApplicationError(
                    "duplicate_application",
                    "This posting already has an application record.",
                )
            row = matching[0]
            if row.state in _LOCKED:
                raise ApplicationError(
                    "duplicate_application",
                    "An existing submission must be reviewed before further action.",
                )
            if (
                row.digest == values["digest"]
                and row.posting_key == target.posting_key
                and (
                    row.state == state
                    or row.state == State.APPROVED
                    and state == State.PREVIEW
                )
            ):
                return view(row)
            row.posting_key = target.posting_key
            row.approved_at = None
            for key, value in values.items():
                setattr(row, key, value)
        _event(session, row)
        return view(row)


@contextmanager
def owned(engine: Engine, user_id: UUID, application_id: UUID, *, lock: bool = False):
    statement = select(ApplicationRow).where(
        ApplicationRow.user_id == user_id, ApplicationRow.id == application_id
    )
    with Session(engine) as session, session.begin():
        row = session.scalar(statement.with_for_update() if lock else statement)
        if row is None:
            raise ApplicationError(
                "application_not_found",
                "The application is unavailable for this profile.",
            )
        yield session, row


def transition(
    session: Session,
    row: ApplicationRow,
    state: State,
    *,
    issue: str | None = None,
    receipt: str | None = None,
) -> Application:
    row.state = state
    row.updated_at = datetime.now(UTC)
    row.issue = issue
    row.receipt = receipt
    if state == State.APPROVED:
        row.approved_at = row.updated_at
    elif state == State.PAUSED:
        row.approved_at = None
    _event(session, row)
    return view(row)


def history(
    engine: Engine,
    user_id: UUID,
    *,
    include_fixtures: bool = False,
    limit: int = 30,
    offset: int = 0,
) -> tuple[HistoryEntry, ...]:
    if not 1 <= limit <= 100:
        raise ValueError("History limit must be between 1 and 100.")
    statement = (
        select(ApplicationRow)
        .where(ApplicationRow.user_id == user_id)
        .order_by(ApplicationRow.updated_at.desc(), ApplicationRow.id)
        .limit(limit)
        .offset(offset)
    )
    if not include_fixtures:
        statement = statement.where(ApplicationRow.mode == "manual")
    with Session(engine) as session:
        return tuple(
            HistoryEntry(
                id=row.id,
                opportunity_id=row.opportunity_id,
                state=row.state,
                updated_at=row.updated_at,
                employer=row.preview["target"]["employer"],
                job_title=row.preview["target"]["job_title"],
                application_url=row.preview["target"]["application_url"],
                mode=row.mode,
            )
            for row in session.scalars(statement)
        )
