"""Reconcile account erasures and invalidate access before restoring service."""

import json
import re
import sys
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.automation.schema import Connection
from nextmove_ai.profile.schema import UserRow
from nextmove_ai.storage.database import open_database

from .beta import erase_account
from .schema import (
    AccessToken,
    AccountDeletion,
    BetaEvent,
    EmailChallenge,
    EmailIdentity,
    EmailInvite,
)

MAX_LEDGER_BYTES = 8 * 1024 * 1024


class Marker(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    deleted_at: AwareDatetime


class Ledger(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    recorded_at: AwareDatetime
    deletions: list[Marker]


def reconcile(session: Session, ledger: Ledger) -> int:
    count = 0
    for marker in ledger.deletions:
        if marker.deleted_at > ledger.recorded_at:
            raise ValueError("Deletion marker is newer than its checkpoint.")
        if user := session.get(UserRow, marker.user_id, with_for_update=True):
            erase_account(session, user)
            count += 1
        session.execute(
            insert(AccountDeletion)
            .values(**marker.model_dump())
            .on_conflict_do_nothing()
        )
    session.execute(delete(AccessToken))
    session.execute(delete(EmailChallenge))
    session.execute(delete(EmailInvite))
    session.execute(delete(BetaEvent))
    session.execute(update(EmailIdentity).values(analytics_opted_in_at=None))
    session.execute(
        update(Connection).values(status="revoked", credential=None, settings={})
    )
    return count


def main() -> None:
    engine = open_database()
    try:
        if sys.argv[1:] == ["checkpoint"]:
            with Session(engine) as session, session.begin():
                session.execute(
                    text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                )
                cutoff: datetime = session.scalar(select(func.transaction_timestamp()))
                rows = session.scalars(
                    select(AccountDeletion).where(AccountDeletion.deleted_at <= cutoff)
                )
                ledger = Ledger(
                    version=1,
                    recorded_at=cutoff,
                    deletions=[
                        Marker(user_id=row.user_id, deleted_at=row.deleted_at)
                        for row in rows
                    ],
                )
                payload = ledger.model_dump_json()
                if len(payload) > MAX_LEDGER_BYTES:
                    raise SystemExit(
                        "Deletion checkpoint exceeds the configured limit."
                    )
                print(payload)
            return
        if sys.argv[1:] == ["reconcile"] and re.fullmatch(
            r"nextmove_restore_[a-z0-9_]{1,35}", engine.url.database or ""
        ):
            raw = sys.stdin.buffer.read(MAX_LEDGER_BYTES + 2).strip()
            if not raw or len(raw) > MAX_LEDGER_BYTES:
                raise SystemExit("Invalid deletion checkpoint size.")
            try:
                ledger = Ledger.model_validate_json(raw)
                with Session(engine) as session, session.begin():
                    count = reconcile(session, ledger)
            except ValueError:
                raise SystemExit("Invalid deletion checkpoint.") from None
            print(
                json.dumps(
                    {
                        "accounts_erased": count,
                        "checkpoint": ledger.recorded_at.isoformat(),
                    }
                )
            )
            return
        raise SystemExit(
            "Use checkpoint or reconcile on a quarantined restore database."
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
