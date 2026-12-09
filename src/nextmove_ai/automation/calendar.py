"""Explicit Calendar setup and idempotent private reminders."""

from datetime import UTC, datetime, time, timedelta
from hashlib import sha256
from urllib.parse import quote
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from .connections import access, active, invalidate, locked_active
from .google import Google, ProviderError
from .schema import Notification

ZONE = ZoneInfo("Asia/Kolkata")
_PATH = "/calendar/v3/calendars"


def setup_calendar(engine: Engine, user_id: UUID, google: Google) -> str:
    """Explicit operator action. Reserve setup before the non-idempotent Calendar create call."""
    connection = active(engine, user_id, "calendar")
    token = access(engine, connection, google)
    with Session(engine) as session, session.begin():
        row = locked_active(session, connection)
        if calendar_id := row.settings.get("calendar_id"):
            return calendar_id
        if row.settings.get("calendar_setup_pending"):
            raise ProviderError("calendar_setup_unconfirmed")
        row.settings = row.settings | {"calendar_setup_pending": True}

    # Do not replay this POST automatically when the response is lost.
    created = google.call(
        token,
        _PATH,
        method="POST",
        body={
            "summary": "NextWork career reminders",
            "timeZone": str(ZONE),
        },
    )
    calendar_id = created.get("id")
    if not isinstance(calendar_id, str) or not calendar_id:
        raise ProviderError("calendar_setup_unconfirmed")
    with Session(engine) as session, session.begin():
        row = locked_active(session, connection)
        row.settings = row.settings | {
            "calendar_id": calendar_id,
            "calendar_setup_pending": False,
        }
    return calendar_id


def publish_reminders(engine: Engine, user_id: UUID, google: Google) -> dict:
    connection = active(engine, user_id, "calendar")
    token = access(engine, connection, google)
    sent = 0
    try:
        with Session(engine) as session, session.begin():
            current = locked_active(session, connection)
            if not (calendar_id := current.settings.get("calendar_id")):
                raise ProviderError("calendar_setup_required")
            base = f"{_PATH}/{quote(calendar_id, safe='')}/events"
            rows = session.scalars(
                select(Notification)
                .where(
                    Notification.user_id == user_id,
                    Notification.kind == "follow_up",
                    Notification.calendar_ref.is_(None),
                )
                .order_by(Notification.created_at, Notification.key)
                .limit(10)
            )
            for row in rows:
                identifier = sha256(f"{user_id}:{row.key}".encode()).hexdigest()
                day = row.created_at.astimezone(ZONE).date() + timedelta(days=1)
                start = datetime.combine(day, time(9), ZONE)
                if start <= datetime.now(UTC):
                    row.calendar_ref = "expired"
                    continue
                marker = {"nextmove": identifier}
                body = {
                    "id": identifier,
                    "summary": "Review a NextWork application follow-up",
                    "visibility": "private",
                    "transparency": "transparent",
                    "start": {"dateTime": start.isoformat(), "timeZone": str(ZONE)},
                    "end": {
                        "dateTime": (start + timedelta(minutes=15)).isoformat(),
                        "timeZone": str(ZONE),
                    },
                    "extendedProperties": {"private": marker},
                }
                try:
                    entry = google.call(
                        token,
                        base,
                        method="POST",
                        params={"sendUpdates": "none"},
                        body=body,
                    )
                except ProviderError as exc:
                    if exc.code != "google_http_409":
                        raise
                    entry = google.call(token, f"{base}/{identifier}")
                if (
                    entry.get("id") != identifier
                    or entry.get("status") == "cancelled"
                    or entry.get("extendedProperties", {}).get("private") != marker
                    or entry.get("attendees")
                ):
                    raise ProviderError("calendar_event_unverified")
                row.calendar_ref = identifier
                sent += 1
    except ProviderError as exc:
        if exc.code == "credential_revoked":
            invalidate(engine, connection)
        raise
    return {"published": sent}
