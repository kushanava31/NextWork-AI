"""Invite-gated email authentication with one-use verification and recovery."""

import argparse
import os
import secrets
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from hashlib import sha256
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, BackgroundTasks, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.profile.models import ProfileInfo
from nextmove_ai.profile.service import initialize_user
from nextmove_ai.storage.database import open_database

from .common import APIError, Database, Principal, enforce_limit
from .schema import AccessToken, EmailChallenge, EmailIdentity, EmailInvite
from .tokens import create_session

router = APIRouter(tags=["Authentication"])
CONSENT_VERSION = "beta-privacy-v2"


class EmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(
        pattern=r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$",
        max_length=254,
    )
    purpose: Literal["login", "register", "recover"] = "login"
    consent: bool = False
    analytics_opt_in: bool = False

    @field_validator("email", mode="before")
    @classmethod
    def normalize(cls, address):
        return address.strip().lower() if isinstance(address, str) else address


class Redeem(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class VerifiedSession(BaseModel):
    token: str
    user_id: str
    expires_at: datetime
    new_account: bool


class ConsentView(BaseModel):
    version: str | None
    recorded_at: datetime | None


def _configuration() -> tuple[str, str, int, str]:
    site, host, sender = (
        os.getenv(name, "")
        for name in ("NEXTMOVE_SITE_URL", "NEXTMOVE_SMTP_HOST", "NEXTMOVE_SMTP_SENDER")
    )
    url = urlsplit(site)
    if (
        not host
        or not sender
        or not url.hostname
        or url.username
        or url.password
        or url.path not in ("", "/")
        or url.query
        or url.fragment
        or (
            url.scheme != "https"
            and not (
                url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
            )
        )
    ):
        raise ValueError("Secure email delivery is not configured.")
    return site.rstrip("/"), host, int(os.getenv("NEXTMOVE_SMTP_PORT", "465")), sender


def deliver(address: str, code: str, config: tuple[str, str, int, str]) -> None:
    site, host, port, sender = config
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = (
        sender,
        address,
        "Your NextWork sign-in link",
    )
    message.set_content(
        f"Open this link and confirm within 15 minutes.\n\n{site}/login#code={code}\n\nIf you did not request it, ignore this email."
    )
    with smtplib.SMTP_SSL(
        host, port, timeout=8, context=ssl.create_default_context()
    ) as smtp:
        if username := os.getenv("NEXTMOVE_SMTP_USERNAME"):
            smtp.login(username, os.environ["NEXTMOVE_SMTP_PASSWORD"])
        smtp.send_message(message)


def beta_enrollment_open() -> bool:
    return os.getenv("NEXTMOVE_BETA_ENROLLMENT_OPEN") == "true"


def _allowed(
    session: Session, email: str, now: datetime, *, lock: bool = False
) -> bool:
    # Invite-only remains a hard gate for new verification, regardless of environment.
    query = select(EmailInvite).where(
        EmailInvite.email == email,
        EmailInvite.expires_at > now,
        EmailInvite.redeemed_at.is_(None),
    )
    entry = session.scalar(query.with_for_update() if lock else query)
    return bool(entry and beta_enrollment_open())


def request_link(engine, request: EmailRequest, config) -> None:
    now = datetime.now(UTC)
    code = secrets.token_urlsafe(32)
    with Session(engine) as session, session.begin():
        identity = session.get(EmailIdentity, request.email)
        if request.purpose == "register":
            if (
                os.getenv("NEXTMOVE_EMAIL_REGISTRATION_ENABLED", "true") != "true"
                or identity
                or not _allowed(session, request.email, now)
            ):
                return
        elif not identity:
            return
        session.execute(delete(EmailChallenge).where(EmailChallenge.expires_at <= now))
        statement = insert(EmailChallenge).values(
            email=request.email,
            digest=sha256(code.encode()).hexdigest(),
            purpose=request.purpose,
            analytics_opt_in=request.analytics_opt_in and request.purpose == "register",
            consent_version=CONSENT_VERSION if request.consent else "",
            expires_at=now + timedelta(minutes=15),
        )
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[EmailChallenge.email],
                set_={
                    key: getattr(statement.excluded, key)
                    for key in (
                        "digest",
                        "purpose",
                        "consent_version",
                        "expires_at",
                        "analytics_opt_in",
                    )
                },
            )
        )
    try:
        deliver(request.email, code, config)
    except (OSError, ValueError, KeyError, smtplib.SMTPException):
        # Keep responses and logs free of address, code and SMTP error bodies.
        import logging

        logging.getLogger("uvicorn.error").warning(
            "NextWork verification email delivery failed."
        )


@router.post("/auth/email/request", status_code=204)
def start_email(
    body: EmailRequest, engine: Database, jobs: BackgroundTasks
) -> Response:
    if body.purpose == "register" and not body.consent:
        raise APIError(
            422, "consent_required", "Confirm the beta data terms before registering."
        )
    try:
        config = _configuration()
    except ValueError:
        raise APIError(
            503, "email_unavailable", "Email sign-in is currently unavailable."
        ) from None
    enforce_limit(engine, f"email:{body.email}", 3, seconds=900)
    jobs.add_task(request_link, engine, body, config)
    return Response(status_code=204)


@router.post("/auth/email/verify")
def verify_email(body: Redeem, engine: Database) -> VerifiedSession:
    digest, now = sha256(body.code.encode()).hexdigest(), datetime.now(UTC)
    with Session(engine) as session, session.begin():
        entry = session.scalar(
            select(EmailChallenge)
            .where(EmailChallenge.digest == digest, EmailChallenge.expires_at > now)
            .with_for_update()
        )
        if not entry:
            raise APIError(
                400, "invalid_link", "This link has expired or was already used."
            )
        identity = session.get(EmailIdentity, entry.email)
        registering = entry.purpose == "register"
        if (
            registering
            and os.getenv("NEXTMOVE_EMAIL_REGISTRATION_ENABLED", "true") == "true"
            and identity is None
            and entry.consent_version == CONSENT_VERSION
            and _allowed(session, entry.email, now, lock=True)
        ):
            owner = initialize_user(session, ProfileInfo())
            invite = session.get_one(EmailInvite, entry.email)
            identity = EmailIdentity(
                email=entry.email,
                user_id=owner,
                verified_at=now,
                consent_version=entry.consent_version,
                consented_at=now,
                cohort=invite.cohort,
                analytics_opted_in_at=now
                if invite.cohort and entry.analytics_opt_in
                else None,
            )
            session.add(identity)
            invite.redeemed_at = now
        elif not identity or registering:
            raise APIError(
                400, "invalid_link", "This link has expired or was already used."
            )
        if entry.purpose == "recover":
            session.execute(
                delete(AccessToken).where(AccessToken.user_id == identity.user_id)
            )
        token, expires = create_session(session, identity.user_id, hours=24)
        session.delete(entry)
        return VerifiedSession(
            token=token,
            user_id=str(identity.user_id),
            expires_at=expires,
            new_account=registering,
        )


@router.get("/auth/consent")
def consent(engine: Database, account: Principal) -> ConsentView:
    with Session(engine) as session:
        record = session.scalar(
            select(EmailIdentity).where(EmailIdentity.user_id == account.user_id)
        )
        return ConsentView(
            version=record.consent_version if record else None,
            recorded_at=record.consented_at if record else None,
        )


@router.delete("/auth/sessions", status_code=204)
def revoke_sessions(engine: Database, account: Principal) -> Response:
    with Session(engine) as session, session.begin():
        session.execute(
            delete(AccessToken).where(AccessToken.user_id == account.user_id)
        )
    return Response(status_code=204)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Authorize one verified email to register for the private beta."
    )
    parser.add_argument("email")
    args = parser.parse_args()
    email = EmailRequest(email=args.email).email
    with Session(open_database()) as session, session.begin():
        statement = insert(EmailInvite).values(
            email=email, expires_at=datetime.now(UTC) + timedelta(days=7)
        )
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[EmailInvite.email],
                set_={"expires_at": statement.excluded.expires_at, "redeemed_at": None},
            )
        )
    print("Invitation enabled for seven days.")


if __name__ == "__main__":
    main()
