"""Operator-issued opaque bearer credentials with DB-backed expiration/revocation."""

import argparse
import re
import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID

from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from nextmove_ai.profile.service import get_profile
from nextmove_ai.storage.database import open_database

from .schema import AccessToken

_FORMAT = re.compile(r"nm_[A-Za-z0-9_-]{43}")


def issue(engine: Engine, user_id: UUID, *, hours: int = 24) -> str:
    if not 1 <= hours <= 168:
        raise ValueError("The token lifetime must be between 1 and 168 hours.")
    get_profile(engine, user_id)
    with Session(engine) as session, session.begin():
        return create_session(session, user_id, hours=hours)[0]


def create_session(
    session: Session, user_id: UUID, *, hours: int
) -> tuple[str, datetime]:
    token = "nm_" + secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(hours=hours)
    session.add(
        AccessToken(
            digest=sha256(token.encode()).hexdigest(),
            user_id=user_id,
            expires_at=expires,
        )
    )
    return token, expires


def authenticate(engine: Engine, token: str) -> AccessToken | None:
    if not _FORMAT.fullmatch(token):
        return None
    with Session(engine) as session:
        return session.scalar(
            select(AccessToken).where(
                AccessToken.digest == sha256(token.encode()).hexdigest(),
                AccessToken.expires_at > datetime.now(UTC),
            )
        )


def revoke(engine: Engine, digest: str) -> None:
    with Session(engine) as session, session.begin():
        session.execute(delete(AccessToken).where(AccessToken.digest == digest))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Issue an access token for an existing profile."
    )
    parser.add_argument("user_id", type=UUID)
    parser.add_argument(
        "--hours", type=int, default=24, choices=range(1, 169), metavar="1-168"
    )
    args = parser.parse_args()
    engine = open_database()
    try:
        print(issue(engine, args.user_id, hours=args.hours))
    except LookupError:
        raise SystemExit("Profile is unavailable.") from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
