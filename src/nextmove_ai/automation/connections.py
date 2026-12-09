"""Encrypted per-user grants and generation-scoped connection updates."""

import json
import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .google import Google, ProviderError
from .schema import Connection


def vault() -> Fernet:
    try:
        return Fernet(os.getenv("NEXTMOVE_AUTOMATION_KEY", "").encode())
    except (ValueError, TypeError):
        raise ProviderError("credential_key_unconfigured") from None


def _identity(row: Connection) -> list[str]:
    return [str(row.user_id), row.kind, row.subject, row.client_id, str(row.generation)]


def _encrypt(row: Connection, token: str) -> bytes:
    return vault().encrypt(
        json.dumps({"binding": _identity(row), "token": token}).encode()
    )


def _decrypt(row: Connection) -> str:
    try:
        value = json.loads(vault().decrypt(row.credential))
        token = value["token"]
        if (
            value["binding"] != _identity(row)
            or not isinstance(token, str)
            or not token
        ):
            raise ValueError
        return token
    except (InvalidToken, ValueError, TypeError, KeyError):
        raise ProviderError("invalid_encrypted_credential") from None


def connect(
    engine: Engine,
    user_id: UUID,
    google: Google,
    grant: dict,
    *,
    label: str | None = None,
) -> None:
    token = grant["access_token"]
    subject = google.subject(token)
    settings = {}
    if google.config.kind == "gmail":
        response = google.call(
            token,
            "/gmail/v1/users/me/labels",
            params={"fields": "labels(id,name,type)"},
        )
        labels = [
            item["id"]
            for item in response.get("labels", [])
            if item.get("type") == "user" and item.get("name") == label
        ]
        if len(labels) != 1:
            raise ProviderError("dedicated_gmail_label_required")
        settings = {"label_id": labels[0], "cursor": None}
    row = Connection(
        user_id=user_id,
        kind=google.config.kind,
        subject=subject,
        client_id=google.config.client_id,
        generation=uuid4(),
        status="active",
        settings=settings,
        updated_at=datetime.now(UTC),
    )
    row.credential = _encrypt(row, grant["refresh_token"])
    with Session(engine) as session, session.begin():
        previous = session.get(Connection, (user_id, row.kind), with_for_update=True)
        if (
            previous
            and previous.subject == subject
            and previous.client_id == row.client_id
            and row.kind == "calendar"
        ):
            row.settings = {**previous.settings}
        values = {
            key: getattr(row, key)
            for key in (
                "subject",
                "client_id",
                "generation",
                "status",
                "credential",
                "settings",
                "updated_at",
            )
        }
        session.execute(
            insert(Connection)
            .values(user_id=user_id, kind=row.kind, **values)
            .on_conflict_do_update(index_elements=["user_id", "kind"], set_=values)
        )


def active(engine: Engine, user_id: UUID, kind: str) -> Connection:
    with Session(engine) as session:
        row = session.get(Connection, (user_id, kind))
        if not row or row.status != "active" or not row.credential:
            raise ProviderError("integration_inactive")
        return row


def invalidate(engine: Engine, connection: Connection) -> None:
    with Session(engine) as session, session.begin():
        session.execute(
            update(Connection)
            .where(
                Connection.user_id == connection.user_id,
                Connection.kind == connection.kind,
                Connection.generation == connection.generation,
            )
            .values(status="revoked", credential=None, updated_at=datetime.now(UTC))
        )


def access(engine: Engine, connection: Connection, google: Google) -> str:
    if (
        google.config.kind != connection.kind
        or google.config.client_id != connection.client_id
    ):
        raise ProviderError("oauth_client_mismatch")
    with Session(engine) as session, session.begin():
        current = locked_active(session, connection)
        ciphertext = current.credential
        credential = _decrypt(current)
    try:
        grant = google.refresh(credential)
    except ProviderError as exc:
        if exc.code == "credential_revoked":
            with Session(engine) as session, session.begin():
                current = locked_active(session, connection)
                if current.credential != ciphertext:
                    raise ProviderError("credential_rotated", retryable=True) from None
                current.status = "revoked"
                current.credential = None
                current.updated_at = datetime.now(UTC)
        raise
    with Session(engine) as session, session.begin():
        current = locked_active(session, connection)
        if grant.get("refresh_token") and current.credential == ciphertext:
            current.credential = _encrypt(current, grant["refresh_token"])
    return grant["access_token"]


def locked_active(session: Session, connection: Connection) -> Connection:
    row = session.scalar(
        select(Connection)
        .where(
            Connection.user_id == connection.user_id,
            Connection.kind == connection.kind,
            Connection.generation == connection.generation,
            Connection.status == "active",
        )
        .with_for_update()
    )
    if not row:
        raise ProviderError("integration_inactive")
    return row


def disconnect(engine: Engine, user_id: UUID, kind: str, google: Google | None) -> bool:
    """Erase the local grant first, then try provider revocation once."""
    token = None
    with Session(engine) as session, session.begin():
        row = session.get(Connection, (user_id, kind), with_for_update=True)
        if not row or row.status != "active":
            return True
        if google and google.config.client_id == row.client_id:
            try:
                token = _decrypt(row)
            except ProviderError:
                pass
        row.status = "revoked"
        row.credential = None
        row.updated_at = datetime.now(UTC)
    if token and google:
        try:
            google.revoke(token)
            return True
        except ProviderError:
            pass
    return False
