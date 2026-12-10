"""Schedule slots, durable worker leases, retries and observable outcomes."""

import logging
import os
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from billiard.exceptions import SoftTimeLimitExceeded
from sqlalchemy import Engine, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from nextmove_ai.profile.schema import UserRow
from nextmove_ai.source_intelligence.access import policy_required

from .calendar import ZONE
from .google import ProviderError
from .schedule import GLOBAL, PERSONAL, SOURCE_MAINTENANCE
from .schema import Connection, Preferences, WorkflowRun
from .workflows import execute

_LOG = logging.getLogger(__name__)
_LEASE = timedelta(minutes=4)
_MAX_ATTEMPTS = 4


def catalogue_enabled() -> bool:
    return os.getenv("NEXTMOVE_AUTOMATION_CATALOG_ENABLED", "").lower() == "true"


def set_enabled(engine: Engine, user_id: UUID, workflow: str, enabled: bool) -> None:
    if workflow not in PERSONAL:
        raise ValueError("Unknown personal workflow.")
    with Session(engine) as session, session.begin():
        session.execute(
            insert(Preferences)
            .values(user_id=user_id, enabled=[])
            .on_conflict_do_nothing()
        )
        row = session.get_one(Preferences, user_id, with_for_update=True)
        flags = set(row.enabled)
        if enabled:
            flags.add(workflow)
        else:
            flags.discard(workflow)
        row.enabled = sorted(flags)


def _enabled(session: Session, workflow: str, scope: str) -> bool:
    if workflow in SOURCE_MAINTENANCE:
        return scope == "catalogue" and (
            catalogue_enabled() or workflow == "source_retention" and policy_required()
        )
    if workflow in GLOBAL:
        return scope == "catalogue" and catalogue_enabled()
    user_id = UUID(scope)
    row = session.get(Preferences, user_id)
    if not row or workflow not in row.enabled:
        return False
    if workflow in {"gmail", "calendar"}:
        connection = session.get(Connection, (user_id, workflow))
        return bool(
            connection
            and connection.status == "active"
            and (workflow != "calendar" or connection.settings.get("calendar_id"))
        )
    return True


def _slot(workflow: str, now: datetime) -> str | None:
    if workflow == "briefing":
        local = now.astimezone(ZONE)
        return local.date().isoformat() if local.hour >= 8 else None
    interval = (GLOBAL | PERSONAL | SOURCE_MAINTENANCE)[workflow]
    return str(int(now.timestamp()) // interval)


def due(engine: Engine, now: datetime) -> tuple[tuple[str, str, str], ...]:
    """Replay the current slots and recover expired claims without repeating completed work."""
    with Session(engine) as session:
        jobs = {
            (kind, "catalogue", _slot(kind, now))
            for kind in (GLOBAL | SOURCE_MAINTENANCE)
            if _enabled(session, kind, "catalogue")
        }
        for preference in session.scalars(select(Preferences)):
            scope = str(preference.user_id)
            jobs.update(
                (kind, scope, _slot(kind, now))
                for kind in preference.enabled
                if _enabled(session, kind, scope)
            )
        recovery = session.scalars(
            select(WorkflowRun)
            .where(
                WorkflowRun.status.in_(("running", "retry")),
                WorkflowRun.next_at <= now,
            )
            .order_by(WorkflowRun.next_at)
            .limit(100)
        )
        jobs.update(
            (row.workflow, row.scope, row.slot)
            for row in recovery
            if _enabled(session, row.workflow, row.scope)
        )
        return tuple(
            sorted(
                key
                for key in jobs
                if key[2] is not None
                and (
                    (row := session.get(WorkflowRun, key)) is None
                    or row.status in {"running", "retry"}
                    and row.next_at <= now
                )
            )
        )


def _claim(
    engine: Engine, key: tuple[str, str, str], now: datetime
) -> tuple[UUID, int] | None:
    kind, scope, slot = key
    with Session(engine) as session, session.begin():
        if kind in PERSONAL and not session.get(
            UserRow, UUID(scope), with_for_update=True
        ):
            return None
        if not _enabled(session, kind, scope):
            return None
        session.execute(
            insert(WorkflowRun)
            .values(
                workflow=kind,
                scope=scope,
                slot=slot,
                status="retry",
                attempts=0,
                lease=uuid4(),
                next_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing()
        )
        row = session.get_one(WorkflowRun, key, with_for_update=True)
        if row.status not in {"running", "retry"} or row.next_at > now:
            return None
        if row.attempts >= _MAX_ATTEMPTS:
            row.status, row.error_code, row.updated_at = (
                "failed",
                "worker_lease_expired",
                now,
            )
            return None
        row.status, row.lease = "running", uuid4()
        row.attempts += 1
        row.next_at, row.updated_at, row.error_code = now + _LEASE, now, None
        return row.lease, row.attempts


def _finish(engine: Engine, key: tuple[str, str, str], lease: UUID, **values) -> None:
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        session.execute(
            update(WorkflowRun)
            .where(
                WorkflowRun.workflow == key[0],
                WorkflowRun.scope == key[1],
                WorkflowRun.slot == key[2],
                WorkflowRun.lease == lease,
                WorkflowRun.status == "running",
            )
            .values(updated_at=now, **values)
        )


def run_job(
    engine: Engine, workflow: str, scope: str, slot: str, *, handler: Callable = execute
) -> int | None:
    """Run one slot. Return the retry delay for a classified transient failure."""
    if workflow not in GLOBAL | PERSONAL | SOURCE_MAINTENANCE:
        return None
    try:
        if workflow in PERSONAL and str(UUID(scope)) != scope:
            return None
        if workflow == "briefing":
            if date.fromisoformat(slot).isoformat() != slot:
                return None
        elif not slot.isascii() or not slot.isdecimal() or len(slot) > 12:
            return None
    except ValueError:
        return None
    key = (workflow, scope, slot)
    lock_text = (
        "catalogue"
        if workflow in GLOBAL | SOURCE_MAINTENANCE
        else f"{workflow}:{scope}"
    )
    lock = int.from_bytes(
        sha256(lock_text.encode()).digest()[:8], byteorder="big", signed=True
    )
    with engine.connect() as connection:
        acquired = connection.scalar(
            text("SELECT pg_try_advisory_lock(:key)"), {"key": lock}
        )
        connection.commit()
        if not acquired:
            return None
        try:
            claim = _claim(engine, key, datetime.now(UTC))
            if not claim:
                return None
            lease, attempts = claim
            try:
                result = handler(engine, workflow, scope, slot)
            except (ProviderError, OperationalError, SoftTimeLimitExceeded) as exc:
                error = (
                    exc
                    if isinstance(exc, ProviderError)
                    else ProviderError(
                        "workflow_timeout"
                        if isinstance(exc, SoftTimeLimitExceeded)
                        else "database_unavailable",
                        retryable=True,
                    )
                )
                delay = min(3600, max(20 * 2 ** (attempts - 1), error.retry_after))
                retry = error.retryable and attempts < _MAX_ATTEMPTS
                _finish(
                    engine,
                    key,
                    lease,
                    status="retry" if retry else "failed",
                    error_code=error.code,
                    next_at=datetime.now(UTC)
                    + timedelta(seconds=delay if retry else 0),
                )
                _LOG.warning(
                    "workflow=%s slot=%s status=%s error=%s",
                    workflow,
                    slot,
                    "retry" if retry else "failed",
                    error.code,
                )
                return delay if retry else None
            except Exception as exc:
                _finish(
                    engine, key, lease, status="failed", error_code="workflow_error"
                )
                _LOG.error(
                    "workflow=%s slot=%s error=%s", workflow, slot, type(exc).__name__
                )
            else:
                partial = result.get("failed", 0) or result.get("partial", 0)
                _finish(
                    engine,
                    key,
                    lease,
                    status="partial" if partial else "succeeded",
                    result=result,
                )
                _LOG.info(
                    "workflow=%s slot=%s status=%s",
                    workflow,
                    slot,
                    "partial" if partial else "succeeded",
                )
        finally:
            try:
                connection.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": lock}
                )
                connection.commit()
            except Exception:
                connection.invalidate()
                raise
    return None
