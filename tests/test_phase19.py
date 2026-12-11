"""Regression checks for quarantine, replay and isolated document parsing."""

import socket
import threading
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from tests.test_profile import _pdf

from nextmove_ai.api.recovery import Ledger, Marker, reconcile
from nextmove_ai.api.schema import AccessToken, AccountDeletion
from nextmove_ai.api.tokens import issue
from nextmove_ai.profile.pdf_transport import (
    PdfWorkerUnavailable,
    extract_pdf,
    receive,
    send,
)
from nextmove_ai.profile.schema import DocumentRow, UserRow
from nextmove_ai.profile.service import create_user, ingest_pdf

TEST_PDF = _pdf("Synthetic Test Candidate\nSkills: Python and SQL")


def test_required_pdf_worker_refuses_local_fallback(monkeypatch):
    monkeypatch.setenv("NEXTMOVE_PDF_REQUIRE_ISOLATION", "true")
    monkeypatch.delenv("NEXTMOVE_PDF_SOCKET", raising=False)
    with pytest.raises(PdfWorkerUnavailable):
        extract_pdf(TEST_PDF)


def test_pdf_worker_response_is_validated(monkeypatch, tmp_path):
    with socket.socket(socket.AF_UNIX) as listener:
        # Use a short relative path because Unix socket paths are bounded.
        monkeypatch.chdir(tmp_path)
        listener.bind("pdf.sock")
        listener.listen()
        monkeypatch.setenv("NEXTMOVE_PDF_SOCKET", "pdf.sock")

        def response():
            with listener.accept()[0] as client:
                if receive(client, len(TEST_PDF)) == TEST_PDF:
                    send(client, b'{"pages":[123]}')

        server = threading.Thread(target=response)
        server.start()
        try:
            with pytest.raises(PdfWorkerUnavailable):
                extract_pdf(TEST_PDF)
        finally:
            server.join(timeout=2)


def test_recovery_erases_deleted_documents_and_invalidates_old_tokens(database):
    erased = create_user(database)
    survivor = create_user(database)
    issue(database, erased)
    issue(database, survivor)
    ingest_pdf(database, erased, "synthetic.pdf", TEST_PDF, preserve_original=True)
    now = datetime.now(UTC)
    ledger = Ledger(
        version=1, recorded_at=now, deletions=[Marker(user_id=erased, deleted_at=now)]
    )
    with Session(database) as session, session.begin():
        assert reconcile(session, ledger) == 1
    with Session(database) as session, session.begin():
        assert reconcile(session, ledger) == 0
        assert session.get(UserRow, erased) is None
        assert session.get(UserRow, survivor) is not None
        assert session.get(AccountDeletion, erased) is not None
        assert (
            session.scalar(select(DocumentRow).where(DocumentRow.user_id == erased))
            is None
        )
        assert session.scalar(select(AccessToken)) is None


def test_private_projects_notifications_and_integration_status(database):
    from uuid import uuid4

    from fastapi.testclient import TestClient

    from nextmove_ai.api.app import create_app
    from nextmove_ai.automation.schema import Connection, Notification

    owner = create_user(database)
    other = create_user(database)
    headers = {"Authorization": f"Bearer {issue(database, owner)}"}
    foreign = {"Authorization": f"Bearer {issue(database, other)}"}
    with Session(database) as session, session.begin():
        session.add(
            Notification(
                user_id=owner,
                key="private-fixture",
                kind="follow_up",
                payload={"label": "Owner-only notification fixture"},
                created_at=datetime.now(UTC),
            )
        )
        session.add(
            Connection(
                user_id=owner,
                kind="gmail",
                subject="synthetic-provider-subject",
                client_id="synthetic-client",
                generation=uuid4(),
                status="active",
                credential=b"synthetic-credential",
                settings={},
                updated_at=datetime.now(UTC),
            )
        )
    with TestClient(create_app(engine=database)) as client:
        project = client.post(
            "/v1/profile/projects",
            headers=headers,
            json={
                "title": "Private project",
                "description": "Implemented a Python tool.",
            },
        )
        assert project.status_code == 201
        assert (
            client.get(
                f"/v1/documents/{project.json()['id']}", headers=foreign
            ).status_code
            == 404
        )
        assert client.get("/v1/profile", headers=foreign).json()["projects"] == []
        assert client.get("/v1/notifications", headers=foreign).json()["items"] == []
        assert "Owner-only" in client.get("/v1/notifications", headers=headers).text
        own = client.get("/v1/integrations", headers=headers)
        other = client.get("/v1/integrations", headers=foreign)
        assert own.status_code == other.status_code == 200
        assert own.json()["connections"] and other.json()["connections"] == []
        assert "synthetic-credential" not in own.text
        assert "synthetic-provider-subject" not in other.text
