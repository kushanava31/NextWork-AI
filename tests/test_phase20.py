"""Private beta gates, opt-in activity and admin-only research views."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tests.test_applications import posting  # noqa: F401

from nextmove_ai.api import email_auth
from nextmove_ai.api.app import create_app
from nextmove_ai.api.schema import BetaEvent, BetaResearch, EmailIdentity
from nextmove_ai.api.tokens import issue
from nextmove_ai.profile.service import create_user


def test_invite_signup_consent_and_deletion(database, monkeypatch):
    operator = create_user(database)
    headers = {"Authorization": f"Bearer {issue(database, operator)}"}
    monkeypatch.setenv("NEXTMOVE_BETA_OPERATOR_IDS", str(operator))
    monkeypatch.setenv("NEXTMOVE_SITE_URL", "http://127.0.0.1:3131")
    monkeypatch.setenv("NEXTMOVE_SMTP_HOST", "smtp.example.invalid")
    monkeypatch.setenv("NEXTMOVE_SMTP_SENDER", "beta@example.invalid")
    inbox = {}
    monkeypatch.setattr(
        email_auth, "deliver", lambda address, code, _: inbox.update({address: code})
    )
    address = "pilot@example.invalid"
    invite = {"email": address, "cohort": "pilot", "adult_confirmed": True, "days": 3}
    with TestClient(create_app(engine=database)) as client:
        root = "/v1/beta"
        invite_path = root + "/admin/invites"
        assert client.get(root + "/admin/metrics").status_code == 401
        assert client.post(invite_path, headers=headers, json=invite).status_code == 503
        monkeypatch.setenv("NEXTMOVE_BETA_ENROLLMENT_OPEN", "true")
        created = client.post(invite_path, headers=headers, json=invite)
        assert created.status_code == 201, created.text
        first = created.json()
        assert first["status"] == "invited" and address not in created.text
        assert (
            client.delete(f"{invite_path}/{first['id']}", headers=headers).status_code
            == 204
        )
        request = {"email": address, "purpose": "register", "consent": True}
        assert client.post("/v1/auth/email/request", json=request).status_code == 204
        assert address not in inbox
        assert (
            client.post(invite_path, headers=headers, json=invite).json()["id"]
            == first["id"]
        )
        assert client.post("/v1/auth/email/request", json=request).status_code == 204
        redeemed = client.post("/v1/auth/email/verify", json={"code": inbox[address]})
        assert redeemed.status_code == 200, redeemed.text
        owner = {"Authorization": f"Bearer {redeemed.json()['token']}"}
        assert client.get(root + "/admin/metrics", headers=owner).status_code == 403
        assert client.get(root + "/admin/reports", headers=owner).status_code == 403
        assert client.get(root + "/analytics", headers=owner).json() == {
            "enabled": False,
            "participant": True,
        }
        event = {"event": "onboarding_completed"}
        assert (
            client.post(root + "/events", headers=owner, json=event).status_code == 204
        )
        with Session(database) as session:
            assert session.scalar(select(func.count()).select_from(BetaEvent)) == 0
        assert (
            client.put(
                root + "/analytics", headers=owner, json={"enabled": True}
            ).status_code
            == 200
        )
        assert (
            client.post(
                root + "/events", headers=owner, json=event | {"prompt": "sensitive"}
            ).status_code
            == 422
        )
        for _ in range(2):
            assert (
                client.post(root + "/events", headers=owner, json=event).status_code
                == 204
            )
        admin = client.get(root + "/admin/metrics", headers=headers)
        assert admin.status_code == 200, admin.text
        assert admin.json()["participants_by_event"] == {"onboarding_completed": 1}
        assert admin.json()["cohorts"]["pilot"]["registered"] == 1
        assert admin.json()["time_to_first_relevant"]["median_seconds"] is None
        assert redeemed.json()["user_id"] not in admin.text
        assert (
            client.put(
                root + "/analytics", headers=owner, json={"enabled": False}
            ).status_code
            == 200
        )
        assert (
            client.post(
                root + "/reports",
                headers=owner,
                json={
                    "category": "security_privacy",
                    "comment": "Synthetic report",
                    "diagnostic_id": str(uuid4()),
                },
            ).status_code
            == 201
        )
        reports = client.get(root + "/admin/reports", headers=headers)
        assert reports.status_code == 200
        assert reports.json()[0]["severity"] == "urgent"
        assert address not in reports.text
        assert "beta_research" in client.get("/v1/account/export", headers=owner).text
        assert (
            client.post(
                "/v1/account/deletion",
                headers=owner,
                json={"confirmation": "DELETE MY ACCOUNT"},
            ).status_code
            == 204
        )
    with Session(database) as session:
        assert session.scalar(select(func.count()).select_from(BetaEvent)) == 0
        assert session.scalar(select(func.count()).select_from(BetaResearch)) == 0
        assert session.get(EmailIdentity, address) is None


def test_analytics_recovery_defaults_to_off(database):
    from nextmove_ai.api.recovery import Ledger, reconcile

    now = datetime.now(UTC)
    owner = create_user(database)
    with Session(database) as session, session.begin():
        session.add(
            EmailIdentity(
                email="restore@example.invalid",
                user_id=owner,
                cohort="pilot",
                verified_at=now,
                consent_version=email_auth.CONSENT_VERSION,
                consented_at=now,
                analytics_opted_in_at=now,
            )
        )
        session.add(
            BetaEvent(
                user_id=owner, event="return_visit", day=now.date(), recorded_at=now
            )
        )
    with Session(database) as session, session.begin():
        reconcile(
            session,
            Ledger(version=1, recorded_at=now + timedelta(seconds=1), deletions=[]),
        )
    with Session(database) as session:
        assert (
            session.get(EmailIdentity, "restore@example.invalid").analytics_opted_in_at
            is None
        )
        assert session.scalar(select(func.count()).select_from(BetaEvent)) == 0


def test_opportunity_judgment_uses_server_scores(database, request):
    listing = request.getfixturevalue("posting")
    owner_id = create_user(database)
    headers = {"Authorization": f"Bearer {issue(database, owner_id)}"}
    with TestClient(create_app(engine=database)) as client:
        path = f"/v1/beta/judgments/{listing['id']}"
        assert (
            client.put(
                path, headers=headers, json={"relevant": True, "evidence_score": 99}
            ).status_code
            == 422
        )
        assert (
            client.put(
                f"/v1/beta/judgments/{uuid4()}",
                headers=headers,
                json={"relevant": True},
            ).status_code
            == 404
        )
        for relevant in (True, False):
            result = client.put(
                path, headers=headers, json={"relevant": relevant, "seen_before": False}
            )
            assert result.status_code == 204, result.text
    with Session(database) as session:
        row = session.scalars(select(BetaResearch)).one()
        assert row.answers["relevant"] is False
        assert 0 <= row.answers["evidence_score"] <= 100
        assert 0 <= row.answers["keyword_score"] <= 100
