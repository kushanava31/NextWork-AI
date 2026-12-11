"""Generate a disposable one-use challenge without contacting an email provider."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_hex, token_urlsafe

from sqlalchemy.orm import Session

from nextmove_ai.api.email_auth import CONSENT_VERSION
from nextmove_ai.api.schema import EmailChallenge, EmailInvite
from nextmove_ai.storage.database import open_database

email = f"phase19-{token_hex(5)}@fixture.example"
code = token_urlsafe(32)
now = datetime.now(UTC)
with Session(open_database()) as session, session.begin():
    session.add(EmailInvite(email=email, expires_at=now + timedelta(minutes=10)))
    session.add(
        EmailChallenge(
            email=email,
            digest=sha256(code.encode()).hexdigest(),
            purpose="register",
            consent_version=CONSENT_VERSION,
            expires_at=now + timedelta(minutes=10),
        )
    )
print(code)
