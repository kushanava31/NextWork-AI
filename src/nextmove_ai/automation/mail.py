"""Label-scoped Gmail header ingestion and conservative event classification."""

import re
from datetime import UTC, datetime, timedelta
from email.header import decode_header, make_header
from email.utils import parseaddr
from hashlib import sha256
from unicodedata import normalize
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.applications.schema import ApplicationRow

from .connections import access, active, invalidate, locked_active
from .google import Google, ProviderError
from .schema import MailSignal, Notification

_RULES = (
    (
        "rejection",
        r"\b(?:not selected|not moving forward|unsuccessful application|application (?:declined|rejected)|regret to inform)\b",
    ),
    (
        "job_alert",
        r"\b(?:job alerts?|new jobs|jobs matching|recommended jobs|internship alerts?)\b",
    ),
    (
        "interview",
        r"\b(?:interview invitation|interview (?:request|scheduled|confirmation)|schedule (?:an|your) interview|invitation to interview)\b",
    ),
    (
        "offer",
        r"\b(?:job offer|offer letter|employment offer|internship offer|offer of employment)\b",
    ),
    (
        "assessment",
        r"\b(?:coding assessment|technical assessment|online assessment|coding challenge)\b",
    ),
    (
        "deadline",
        r"\b(?:application deadline|applications close|registration deadline)\b",
    ),
    (
        "follow_up",
        r"\b(?:follow up request|please follow up|action required|response requested)\b",
    ),
    ("recruiter_reply", r"\b(?:recruiter reply|response from the recruiting team)\b"),
    (
        "confirmation",
        r"\b(?:application received|application confirmation|thank you for applying|application submitted|received your application)\b",
    ),
)
_PATTERNS = tuple((kind, re.compile(pattern)) for kind, pattern in _RULES)
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


def normalized(value: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", normalize("NFKC", value).casefold()))


def parse_subject(value: str) -> str:
    try:
        return normalized(str(make_header(decode_header(value[:1000]))))
    except (UnicodeError, LookupError, ValueError):
        return ""


def classify(subject: str) -> str | None:
    return next((kind for kind, pattern in _PATTERNS if pattern.search(subject)), None)


def _application_id(
    applications: list[ApplicationRow], subject: str, observed: datetime
) -> UUID | None:
    padded = f" {subject} "
    identifiers = []
    for row in applications:
        target = row.preview["target"]
        company = normalized(target["employer"])
        title = normalized(target["job_title"])
        if (
            len(company) >= 3
            and len(title) >= 5
            and f" {company} " in padded
            and f" {title} " in padded
            and row.updated_at - timedelta(days=1) <= observed
        ):
            identifiers.append(row.id)
    return identifiers[0] if len(identifiers) == 1 else None


def notify(
    session: Session, user_id: UUID, key: str, kind: str, payload: dict, now: datetime
) -> bool:
    preference = session.execute(
        text(
            "SELECT data FROM workspace_items WHERE user_id=:owner AND kind='preferences' AND key='main'"
        ),
        {"owner": user_id},
    ).scalar_one_or_none()
    prefs = preference or {}
    mode = prefs.get("notifications", "all")
    if mode == "mute" or (mode == "important" and kind in {"briefing", "job_alert"}):
        return False
    deliver_after = None
    if "quiet_start" in prefs or "quiet_end" in prefs:
        start, stop = prefs.get("quiet_start", 22), prefs.get("quiet_end", 8)
        local = now.astimezone(ZoneInfo("Asia/Kolkata"))
        quiet = (
            start <= local.hour < stop
            if start < stop
            else start != stop and (local.hour >= start or local.hour < stop)
        )
        if quiet:
            deliver_after = local.replace(hour=stop, minute=0, second=0, microsecond=0)
            if deliver_after <= local:
                deliver_after += timedelta(days=1)
    return (
        session.scalar(
            insert(Notification)
            .values(
                user_id=user_id,
                key=key,
                kind=kind,
                payload=payload,
                created_at=now,
                deliver_after=deliver_after,
            )
            .on_conflict_do_nothing()
            .returning(Notification.key)
        )
        is not None
    )


def _fetch_page(
    google: Google, token: str, settings: dict, start: int, end: int, page: str | None
):
    parameters = {
        "labelIds": settings["label_id"],
        "includeSpamTrash": "false",
        "q": f"after:{start} before:{end}",
        "maxResults": 25,
        "fields": "messages(id),nextPageToken",
    }
    if page:
        parameters["pageToken"] = page
    listing = google.call(token, "/gmail/v1/users/me/messages", params=parameters)
    return listing.get("messages", []), listing.get("nextPageToken")


def _metadata(google: Google, token: str, item: dict, label: str, start: int, end: int):
    identifier = item.get("id", "")
    if not isinstance(identifier, str) or not _ID.fullmatch(identifier):
        raise ProviderError("invalid_gmail_message_id")
    try:
        value = google.call(
            token,
            f"/gmail/v1/users/me/messages/{identifier}",
            params={
                "format": "metadata",
                "metadataHeaders": ["Subject", "From"],
                "fields": "id,threadId,labelIds,internalDate,payload(headers)",
            },
        )
    except ProviderError as exc:
        if exc.code == "google_http_404":
            return None
        raise
    if value.get("id") != identifier or label not in value.get("labelIds", []):
        return None
    try:
        observed = datetime.fromtimestamp(int(value["internalDate"]) / 1000, UTC)
    except (KeyError, ValueError, TypeError, OverflowError, OSError):
        return None
    if not start <= observed.timestamp() < end:
        return None
    headers = value.get("payload", {}).get("headers", [])
    subject = next(
        (
            item["value"]
            for item in headers
            if item.get("name", "").lower() == "subject"
        ),
        "",
    )
    if not isinstance(subject, str):
        return None
    subject = parse_subject(subject)
    kind = classify(subject)
    raw_sender = next(
        (
            entry.get("value", "")
            for entry in headers
            if entry.get("name", "").lower() == "from"
        ),
        "",
    )
    sender = (
        parseaddr(raw_sender[:500])[1].rpartition("@")[2].lower()
        if isinstance(raw_sender, str)
        else ""
    )
    thread = value.get("threadId")
    return (
        (
            identifier,
            kind,
            subject,
            observed,
            sender,
            thread if isinstance(thread, str) and _ID.fullmatch(thread) else "",
        )
        if kind
        else None
    )


def poll_gmail(engine: Engine, user_id: UUID, google: Google, now: datetime) -> dict:
    connection = active(engine, user_id, "gmail")
    token = access(engine, connection, google)
    settings = connection.settings.copy()
    end = settings.get("window_end") or int(now.timestamp())
    start = max((settings.get("cursor") or 0) - 3600, end - 7 * 86400)
    page = settings.get("page")
    processed = 0
    # Persist each page. High-volume labels are drained over successive ticks.
    for _ in range(2):
        try:
            try:
                entries, following = _fetch_page(
                    google, token, settings, start, end, page
                )
            except ProviderError as exc:
                if not page or exc.code != "google_http_400":
                    raise
                page = None
                entries, following = _fetch_page(
                    google, token, settings, start, end, page
                )
            signals = [
                signal
                for entry in entries
                if (
                    signal := _metadata(
                        google, token, entry, settings["label_id"], start, end
                    )
                )
            ]
        except ProviderError as exc:
            if exc.code == "credential_revoked":
                invalidate(engine, connection)
            raise
        with Session(engine) as session, session.begin():
            row = locked_active(session, connection)
            if row.settings != settings:
                return {"stored": processed, "superseded": True}
            applications = list(
                session.scalars(
                    select(ApplicationRow).where(
                        ApplicationRow.user_id == user_id,
                        ApplicationRow.mode == "manual",
                        ApplicationRow.state == "reported",
                    )
                )
            )
            for identifier, kind, subject, observed, sender, thread in signals:
                key = sha256(f"{connection.subject}\0{identifier}".encode()).hexdigest()
                candidate = (
                    None
                    if kind == "job_alert"
                    else _application_id(applications, subject, observed)
                )
                application = next(
                    (item for item in applications if item.id == candidate), None
                )
                host = (
                    urlsplit(application.preview["target"]["application_url"]).hostname
                    if application
                    else None
                )
                sender_consistent = bool(sender and sender == host)
                thread_key = (
                    sha256(f"{connection.subject}\0{thread}".encode()).hexdigest()
                    if thread
                    else None
                )
                signal = session.scalar(
                    insert(MailSignal)
                    .values(
                        user_id=user_id,
                        message_key=key,
                        kind=kind,
                        received_at=observed,
                        application_id=None,
                    )
                    .on_conflict_do_nothing()
                    .returning(MailSignal.message_key)
                )
                if signal:
                    notify(
                        session,
                        user_id,
                        f"mail:{key}",
                        kind,
                        {
                            "received_at": observed.isoformat(),
                            "source": "gmail_subject",
                            "application_id": None,
                            "suggested_application_id": str(candidate)
                            if candidate
                            else None,
                            "sender_consistent_with_application_host": sender_consistent,
                            "thread_fingerprint": thread_key,
                            "signal_id": key,
                            "review_required": True,
                            "gmail_message_id": identifier,
                        },
                        now,
                    )
                    processed += 1
            settings = settings | {
                "window_end": end if following else None,
                "page": following,
                "cursor": settings.get("cursor") if following else end,
            }
            row.settings = settings
        if not following:
            break
        page = following
    return {"stored": processed, "more_pages": bool(page and settings.get("page"))}
