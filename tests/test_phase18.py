"""Product workspace flows with disposable accounts and simulated provider replies."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.test_applications import posting  # noqa: F401
from tests.test_profile import _pdf

from nextmove_ai.api import email_auth
from nextmove_ai.api.app import create_app
from nextmove_ai.api.schema import EmailInvite
from nextmove_ai.api.tokens import issue
from nextmove_ai.automation.google import Google
from nextmove_ai.profile.service import create_user


def _owner(database):
    return {"Authorization": f"Bearer {issue(database, create_user(database))}"}


def test_email_invite_verification_replay_recovery_and_consent(database, monkeypatch):
    inbox = {}
    monkeypatch.setenv("NEXTMOVE_BETA_ENROLLMENT_OPEN", "true")
    monkeypatch.setenv("NEXTMOVE_SITE_URL", "http://127.0.0.1:3128")
    monkeypatch.setenv("NEXTMOVE_SMTP_HOST", "smtp.example.invalid")
    monkeypatch.setenv("NEXTMOVE_SMTP_SENDER", "nextwork@example.invalid")
    monkeypatch.setattr(
        email_auth, "deliver", lambda email, code, _: inbox.update({email: code})
    )
    invited = "case@example.invalid"
    with Session(database) as session, session.begin():
        session.add(
            EmailInvite(email=invited, expires_at=datetime.now(UTC) + timedelta(days=1))
        )
    with TestClient(create_app(engine=database, user_limit=500)) as client:
        request = "/v1/auth/email/request"
        verify = "/v1/auth/email/verify"
        assert (
            client.post(
                request, json={"email": invited, "purpose": "register"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                request,
                json={
                    "email": "nobody@example.invalid",
                    "purpose": "register",
                    "consent": True,
                },
            ).status_code
            == 204
        )
        assert not inbox
        assert (
            client.post(
                request,
                json={
                    "email": "CASE@example.invalid",
                    "purpose": "register",
                    "consent": True,
                },
            ).status_code
            == 204
        )
        body = {"code": inbox[invited]}
        accepted = client.post(verify, json=body)
        assert accepted.status_code == 200 and accepted.json()["new_account"]
        header = {"Authorization": f"Bearer {accepted.json()['token']}"}
        assert client.post(verify, json=body).status_code == 400
        assert (
            client.get("/v1/auth/consent", headers=header).json()["version"]
            == email_auth.CONSENT_VERSION
        )
        assert (
            client.post(
                request, json={"email": invited, "purpose": "recover"}
            ).status_code
            == 204
        )
        recovered = client.post(verify, json={"code": inbox[invited]}).json()
        assert recovered["user_id"] == accepted.json()["user_id"]
        assert client.get("/v1/auth/me", headers=header).status_code == 401
        header = {"Authorization": f"Bearer {recovered['token']}"}
        assert client.delete("/v1/auth/sessions", headers=header).status_code == 204
        assert client.get("/v1/auth/me", headers=header).status_code == 401


def test_owner_scoped_import_calendar_resume_export_and_deletion(database):
    owner, foreign = _owner(database), _owner(database)
    preferences = "/v1/workspace/items/preferences"
    calendar = "/v1/workspace/items/calendar"
    upload = _pdf("Case study\nSkills: Python")
    with TestClient(create_app(engine=database, user_limit=500)) as client:
        assert (
            client.put(
                f"{preferences}/main", json={"onboarding": "projects"}, headers=owner
            ).status_code
            == 204
        )
        body = {
            "preferences": {
                "onboarding": "resume",
                "saved_searches": ["/app/discover/fresher-jobs?q=python"],
            }
        }
        for _ in range(2):
            assert (
                client.post(
                    "/v1/workspace/import", json=body, headers=owner
                ).status_code
                == 204
            )
        assert (
            client.get(preferences, headers=owner).json()[0]["data"]["onboarding"]
            == "projects"
        )
        assert client.get(preferences, headers=foreign).json() == []
        assert (
            client.put(
                f"{preferences}/main",
                json={"saved_searches": ["//outside.example/"]},
                headers=owner,
            ).status_code
            == 422
        )
        assert (
            client.put(
                f"{calendar}/test",
                json={
                    "title": "Interview",
                    "starts_at": "2026-12-12T10:00:00+05:30",
                    "category": "interview",
                },
                headers=owner,
            ).status_code
            == 204
        )
        assert client.get(calendar, headers=foreign).json() == []
        doc = client.post(
            "/v1/documents",
            files={"file": ("source.pdf", upload, "application/pdf")},
            headers=owner,
        )
        assert doc.status_code == 201
        original = f"/v1/documents/{doc.json()['id']}/original"
        assert client.get(original, headers=owner).content == upload
        assert client.get(original, headers=foreign).status_code == 404
        resume = "/v1/workspace/items/resume"
        draft = {
            "title": "Python version",
            "body": "Reviewed project details",
            "original_id": doc.json()["id"],
        }
        assert (
            client.put(f"{resume}/version-one", json=draft, headers=owner).status_code
            == 204
        )
        assert (
            client.put(f"{resume}/version-one", json=draft, headers=foreign).status_code
            == 404
        )
        assert (
            client.get(resume, headers=owner).json()[0]["data"]["title"]
            == draft["title"]
        )
        exported = client.get("/v1/account/export", headers=owner).text
        assert '"workspace_items"' in exported and "original_pdf" not in exported
        assert (
            client.post(
                "/v1/account/deletion",
                json={"confirmation": "DELETE MY ACCOUNT"},
                headers=owner,
            ).status_code
            == 204
        )
        assert client.get(calendar, headers=owner).status_code == 401


def test_google_web_gate_pkce_owner_state_and_revocation(database, monkeypatch):
    owner, foreign = _owner(database), _owner(database)
    monkeypatch.setenv("NEXTMOVE_SITE_URL", "http://127.0.0.1:3128")
    monkeypatch.setenv("NEXTMOVE_GOOGLE_GMAIL_CLIENT_ID", "local-fixture")
    monkeypatch.setenv("NEXTMOVE_GOOGLE_GMAIL_CLIENT_SECRET", "local-fixture-secret")
    monkeypatch.setenv("NEXTMOVE_AUTOMATION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("NEXTMOVE_GOOGLE_WEB_APPROVED", "false")
    monkeypatch.setattr(
        Google,
        "exchange",
        lambda self, code, redirect, verifier: {
            "access_token": "fixture-access",
            "refresh_token": "fixture-refresh",
        },
    )
    monkeypatch.setattr(Google, "subject", lambda self, token: "fixture-subject")
    monkeypatch.setattr(
        Google,
        "call",
        lambda *args, **kwargs: {
            "labels": [{"id": "L_1", "name": "NextWork", "type": "user"}]
        },
    )
    monkeypatch.setattr(Google, "revoke", lambda *args, **kwargs: None)
    start, finish = (
        "/v1/integrations/google/gmail/start",
        "/v1/integrations/google/complete",
    )
    with TestClient(create_app(engine=database, user_limit=500)) as client:
        assert (
            client.post(start, headers=owner, json={"label": "NextWork"}).status_code
            == 503
        )
        monkeypatch.setenv("NEXTMOVE_GOOGLE_WEB_APPROVED", "true")
        auth = client.post(start, headers=owner, json={"label": "NextWork"})
        parsed = urlparse(auth.json()["url"])
        query = parse_qs(parsed.query)
        assert parsed.hostname == "accounts.google.com" and query[
            "code_challenge_method"
        ] == ["S256"]
        payload = {"state": query["state"][0], "code": "fixture-code"}
        assert client.post(finish, headers=foreign, json=payload).status_code == 400
        assert client.post(finish, headers=owner, json=payload).status_code == 204
        assert client.post(finish, headers=owner, json=payload).status_code == 400
        assert (
            client.get("/v1/integrations", headers=owner).json()["connections"][0][
                "status"
            ]
            == "active"
        )
        assert (
            "fixture-refresh"
            not in client.get("/v1/account/export", headers=owner).text
        )
        assert client.delete("/v1/integrations/gmail", headers=owner).json()[
            "provider_revocation_confirmed"
        ]
        assert (
            client.delete("/v1/integrations/mail/data", headers=owner).status_code
            == 204
        )


def test_confirmed_calendar_reminder_is_deduplicated_and_defers_for_quiet_hours(
    database,
):
    from sqlalchemy import select

    from nextmove_ai.automation.schema import Notification
    from nextmove_ai.automation.workflows import _reminders

    owner = _owner(database)
    now = datetime(2026, 12, 10, 19, tzinfo=UTC)
    with TestClient(create_app(engine=database)) as client:
        user_id = client.get("/v1/auth/me", headers=owner).json()["user_id"]
        assert (
            client.put(
                "/v1/workspace/items/preferences/main",
                headers=owner,
                json={"quiet_start": 22, "quiet_end": 8},
            ).status_code
            == 204
        )
        for key, confirmed in (("planned", True), ("tentative", False)):
            assert (
                client.put(
                    f"/v1/workspace/items/calendar/{key}",
                    headers=owner,
                    json={
                        "title": "Test assessment",
                        "category": "assessment",
                        "confirmed": confirmed,
                        "starts_at": (now + timedelta(hours=12)).isoformat(),
                    },
                ).status_code
                == 204
            )
    from uuid import UUID

    assert _reminders(database, UUID(user_id), now) == {"created": 1}
    assert _reminders(database, UUID(user_id), now) == {"created": 0}
    with Session(database) as session:
        notice = session.scalar(select(Notification))
        assert notice.kind == "calendar_reminder"
        assert notice.deliver_after == datetime(2026, 12, 11, 2, 30, tzinfo=UTC)


def test_listing_backed_drafts_and_manual_capability_scope(database, posting):  # noqa: F811
    owner, foreign = _owner(database), _owner(database)
    identifier = str(posting["id"])
    with TestClient(create_app(engine=database)) as client:
        created = client.post(
            "/v1/applications", headers=owner, data={"opportunity_id": identifier}
        )
        assert created.status_code == 200
        application_id = created.json()["id"]
        message = f"/v1/workspace/communication/{application_id}?purpose=follow-up"
        assert posting["company"] in client.get(message, headers=owner).json()["body"]
        assert client.get(message, headers=foreign).status_code == 404
        practice = client.get(f"/v1/workspace/interview/{identifier}", headers=owner)
        assert practice.json()["title"] == posting["title"]
        assert (
            client.put(
                "/v1/workspace/items/interview/first-attempt",
                headers=owner,
                json={
                    "opportunity_id": identifier,
                    "prompt": practice.json()["practice_questions"][0],
                    "answer": "I wrote a test case.",
                },
            ).status_code
            == 204
        )
        assert client.get("/v1/workspace/items/interview", headers=foreign).json() == []
        capabilities = client.get("/v1/application-capabilities", headers=owner).json()
        assert all(
            not row["submit"]
            for row in capabilities
            if row["support"] != "fixture_only"
        )
