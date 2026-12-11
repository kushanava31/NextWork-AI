"""Mocked Google APIs with real PostgreSQL automation checkpoints."""

import json
import os
from datetime import UTC, datetime, timedelta
from threading import Event
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tests.test_applications import posting  # noqa: F401

from nextmove_ai.profile.service import create_user

pytest.importorskip("cryptography")
pytest.importorskip("celery")

from cryptography.fernet import Fernet

from nextmove_ai.automation.calendar import publish_reminders, setup_calendar
from nextmove_ai.automation.connections import access, active, connect, disconnect
from nextmove_ai.automation.google import (
    Google,
    OAuthClient,
    ProviderError,
    desktop_grant,
)
from nextmove_ai.automation.mail import classify, notify, parse_subject, poll_gmail
from nextmove_ai.automation.queue import due, run_job, set_enabled
from nextmove_ai.automation.schema import (
    Connection,
    MailSignal,
    Notification,
    WorkflowRun,
)
from nextmove_ai.automation.workflows import execute

_GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
_CAL_SCOPE = "https://www.googleapis.com/auth/calendar.app.created"
_GRANT = {"access_token": "access-fixture", "refresh_token": "refresh-fixture"}


@pytest.fixture(autouse=True)
def credential_key(monkeypatch):
    monkeypatch.setenv("NEXTMOVE_AUTOMATION_KEY", Fernet.generate_key().decode())


def _google(handler, kind="gmail"):
    return Google(
        httpx.Client(transport=httpx.MockTransport(handler)),
        OAuthClient(kind, f"{kind}-fixture-id", "test-secret"),
    )


def _shared(request):
    if request.url.path == "/v1/userinfo":
        return httpx.Response(200, json={"sub": "mock-subject"})
    if request.url.path.endswith("/labels"):
        return httpx.Response(
            200,
            json={
                "labels": [
                    {"id": "Label_83", "name": "NextMove", "type": "user"},
                    {"id": "INBOX", "name": "INBOX", "type": "system"},
                ]
            },
        )
    return None


def _token(request):
    assert request.url.path == "/token"
    assert parse_qs(request.content.decode())["refresh_token"] == ["refresh-fixture"]
    return httpx.Response(
        200, json={"access_token": "new-access", "token_type": "Bearer"}
    )


def test_desktop_oauth_state_pkce_scope_and_offline_exchange():
    from threading import Thread

    requests = []

    def token(request):
        payload = parse_qs(request.content.decode())
        assert payload["grant_type"] == ["authorization_code"]
        assert payload["code"] == ["test-code"]
        requests.append(payload)
        return httpx.Response(
            200,
            json=_GRANT | {"scope": f"openid {_GMAIL_SCOPE}", "token_type": "Bearer"},
        )

    browser = []
    with _google(token).http as http:
        google = Google(http, OAuthClient("gmail", "desktop-id", "desktop-secret"))

        def authorize(url):
            params = parse_qs(urlsplit(url).query)
            assert params["scope"] == [f"openid {_GMAIL_SCOPE}"]
            assert params["code_challenge_method"] == ["S256"]
            assert params["access_type"] == ["offline"]
            redirect = params["redirect_uri"][0]

            def callback():
                with httpx.Client(trust_env=False) as client:
                    browser.append(
                        client.get(
                            redirect, params={"state": "forged", "code": "bad"}
                        ).status_code
                    )
                    browser.append(
                        client.get(
                            redirect,
                            params={"state": params["state"][0], "code": "test-code"},
                        ).status_code
                    )

            thread = Thread(target=callback)
            thread.start()
            browser.append(thread)

        grant = desktop_grant(google, authorize, timeout=5)
        browser[0].join()
    assert grant["refresh_token"] == "refresh-fixture"
    assert browser[1:] == [400, 200]
    assert len(requests) == 1 and len(requests[0]["code_verifier"][0]) >= 43


def test_revoked_credentials_clear_ciphertext_and_disable_work(database):
    user = create_user(database)

    def handler(request):
        return _shared(request) or httpx.Response(400, json={"error": "invalid_grant"})

    google = _google(handler)
    with google.http:
        connect(database, user, google, _GRANT, label="NextMove")
        connection = active(database, user, "gmail")
        assert b"refresh-fixture" not in connection.credential
        set_enabled(database, user, "gmail", True)
        assert any(item[0] == "gmail" for item in due(database, datetime.now(UTC)))
        with pytest.raises(ProviderError, match="credential_revoked") as error:
            access(database, connection, google)
        assert not error.value.retryable
    with Session(database) as session:
        row = session.get_one(Connection, (user, "gmail"))
        assert row.status == "revoked" and row.credential is None
    assert due(database, datetime.now(UTC)) == ()


def test_explicit_revoke_is_local_even_when_provider_unavailable(database):
    user = create_user(database)

    def handler(request):
        if request.url.path == "/revoke":
            assert request.method == "POST"
            return httpx.Response(503)
        return _shared(request)

    google = _google(handler)
    with google.http:
        connect(database, user, google, _GRANT, label="NextMove")
        assert not disconnect(database, user, "gmail", google)
        with pytest.raises(ProviderError, match="integration_inactive"):
            active(database, user, "gmail")


def test_revocation_invalidates_refresh_already_in_flight(database):
    user = create_user(database)

    def handler(request):
        if request.url.path == "/token":
            disconnect(database, user, "gmail", None)
            return _token(request)
        return _shared(request)

    google = _google(handler)
    with google.http:
        connect(database, user, google, _GRANT, label="NextMove")
        connection = active(database, user, "gmail")
        with pytest.raises(ProviderError, match="integration_inactive"):
            access(database, connection, google)


def test_stale_refresh_error_does_not_revoke_rotated_credential(database):
    user = create_user(database)

    def rotated(request):
        if request.url.path == "/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "fixture-access",
                    "refresh_token": "rotated-fixture",
                    "token_type": "Bearer",
                },
            )
        return _shared(request)

    def stale(request):
        if request.url.path == "/token":
            with fresh.http:
                assert (
                    access(database, active(database, user, "gmail"), fresh)
                    == "fixture-access"
                )
            return httpx.Response(400, json={"error": "invalid_grant"})
        return _shared(request)

    fresh, original = _google(rotated), _google(stale)
    with original.http:
        connect(database, user, original, _GRANT, label="NextMove")
        before = active(database, user, "gmail")
        with pytest.raises(ProviderError, match="credential_rotated") as error:
            access(database, before, original)
        assert error.value.retryable
        assert before.credential != active(database, user, "gmail").credential


def test_celery_task_translates_queue_outcome_into_bounded_retry(monkeypatch):
    from celery.exceptions import Retry

    from nextmove_ai.automation import celery_app

    disposed = []

    class Engine:
        def dispose(self):
            disposed.append(True)

    engine = Engine()
    monkeypatch.setattr(celery_app, "open_database", lambda **_: engine)
    monkeypatch.setattr(celery_app, "run_job", lambda *_: 45)

    def retry(*, countdown):
        assert countdown == 45
        return Retry(when=countdown)

    monkeypatch.setattr(celery_app.perform, "retry", retry)
    with pytest.raises(Retry):
        celery_app.perform.run("discovery", "global", "100")
    assert celery_app.perform.max_retries == 4
    assert disposed == [True]


def test_worker_consumes_a_redis_delivery(monkeypatch):
    from celery.contrib.testing.worker import start_worker

    from nextmove_ai.automation import celery_app

    redis_url = os.environ.get("NEXTMOVE_TEST_REDIS_URL")
    if not redis_url:
        pytest.skip("Set NEXTMOVE_TEST_REDIS_URL to a disposable Redis broker.")
    monkeypatch.setenv("CELERY_BROKER_URL", redis_url)
    completed = Event()
    calls = []
    queue = f"nextmove-test-{uuid4().hex}"

    def run(_engine, *args):
        calls.append(args)
        completed.set()

    monkeypatch.setattr(celery_app, "run_job", run)
    with start_worker(celery_app.app, queues=[queue], perform_ping_check=False):
        celery_app.perform.apply_async(
            args=("briefing", str(uuid4()), "2026-12-09"), queue=queue
        )
        assert completed.wait(10)
    assert len(calls) == 1
    assert calls[0][0] == "briefing"


def test_gmail_overlap_deduplicates_without_downloading_content(database):
    user = create_user(database)
    now = datetime.now(UTC)
    subjects = {
        "a1": "Interview invitation for Python Engineer",
        "a2": "Private family note",
        "a3": "Job alert: new jobs for engineering students",
        "a4": "Offer letter from unrelated label",
    }
    paths = []

    def handler(request):
        paths.append(request.url.path)
        if request.url.path.startswith("/gmail/"):
            assert request.url.host == "gmail.googleapis.com"
        shared = _shared(request)
        if shared is not None:
            return shared
        if request.url.path == "/token":
            return _token(request)
        if request.url.path.endswith("/messages"):
            assert request.url.params["labelIds"] == "Label_83"
            assert request.url.params["q"].startswith("after:")
            return httpx.Response(
                200, json={"messages": [{"id": key} for key in subjects]}
            )
        key = request.url.path.rsplit("/", 1)[1]
        assert request.url.params["format"] == "metadata"
        assert request.url.params["metadataHeaders"] == "Subject"
        return httpx.Response(
            200,
            json={
                "id": key,
                "labelIds": ["Label_83"] if key != "a4" else ["OTHER"],
                "internalDate": str(
                    int((now - timedelta(seconds=35)).timestamp() * 1000)
                ),
                "payload": {"headers": [{"name": "Subject", "value": subjects[key]}]},
            },
        )

    google = _google(handler)
    with google.http:
        connect(database, user, google, _GRANT, label="NextMove")
        assert poll_gmail(database, user, google, now)["stored"] == 2
        assert (
            poll_gmail(database, user, google, now + timedelta(minutes=10))["stored"]
            == 0
        )
    with Session(database) as session:
        signals = session.scalars(select(MailSignal).order_by(MailSignal.kind)).all()
        assert [row.kind for row in signals] == ["interview", "job_alert"]
        assert all(row.application_id is None for row in signals)
        rows = session.scalars(select(Notification)).all()
        assert len(rows) == 2
        assert "Private family note" not in json.dumps([row.payload for row in rows])
        assert (
            session.get_one(Connection, (user, "gmail")).settings["cursor"] is not None
        )
    assert all("attachment" not in path for path in paths)


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("=?utf-8?q?Application_received?=", "confirmation"),
        ("Application rejected after interview invitation", "rejection"),
        ("Job offer and offer letter", "offer"),
        ("Coffee on Saturday?", None),
    ],
)
def test_subject_classifications(subject, expected):
    assert classify(parse_subject(subject)) == expected


def test_calendar_private_insert_reconciles_duplicate_event(database):
    user = create_user(database)
    inserted = {}

    def handler(request):
        if request.url.path == "/v1/userinfo":
            return _shared(request)
        if request.url.path == "/token":
            return _token(request)
        if request.url.path.endswith("/calendars"):
            assert request.method == "POST"
            return httpx.Response(200, json={"id": "fixture-calendar@example.test"})
        if request.method == "POST":
            assert request.url.params["sendUpdates"] == "none"
            inserted.update(json.loads(request.content))
            assert inserted["visibility"] == "private" and "attendees" not in inserted
            return httpx.Response(409)
        assert request.url.path.endswith(inserted["id"])
        return httpx.Response(200, json=inserted)

    google = _google(handler, "calendar")
    with google.http:
        connect(database, user, google, _GRANT)
        assert setup_calendar(database, user, google) == "fixture-calendar@example.test"
        with Session(database) as session, session.begin():
            notify(session, user, "follow_up:test", "follow_up", {}, datetime.now(UTC))
        assert publish_reminders(database, user, google) == {"published": 1}
        assert publish_reminders(database, user, google) == {"published": 0}


def test_workflow_retry_redelivery_and_disable(database):
    user_id = create_user(database)
    set_enabled(database, user_id, "recommendations", True)
    scope = str(user_id)
    calls = []

    def handler(*_args):
        calls.append(True)
        if len(calls) == 1:
            raise ProviderError("rate_limited", retryable=True, retry_after=40)
        return {"count": 1}

    assert run_job(database, "recommendations", scope, "100", handler=handler) == 40
    assert run_job(database, "recommendations", scope, "100", handler=handler) is None
    with Session(database) as session, session.begin():
        row = session.get_one(WorkflowRun, ("recommendations", scope, "100"))
        assert row.status == "retry" and row.error_code == "rate_limited"
        row.next_at = datetime.now(UTC) - timedelta(seconds=1)
    assert run_job(database, "recommendations", scope, "100", handler=handler) is None
    assert run_job(database, "recommendations", scope, "100", handler=handler) is None
    with Session(database) as session:
        row = session.get_one(WorkflowRun, ("recommendations", scope, "100"))
        assert row.status == "succeeded" and row.attempts == 2
    set_enabled(database, user_id, "recommendations", False)
    assert run_job(database, "recommendations", scope, "101", handler=handler) is None
    assert len(calls) == 2


def test_permanent_failure_and_repeated_daily_briefing(database):
    user = create_user(database)
    scope = str(user)
    set_enabled(database, user, "briefing", True)
    set_enabled(database, user, "recommendations", True)
    day = "2026-12-09"

    def failure(*_args):
        raise ProviderError("credential_revoked")

    run_job(database, "recommendations", scope, "123", handler=failure)
    run_job(database, "briefing", scope, day)
    run_job(database, "briefing", scope, day)
    # Idempotent even if the producer replays the notification write separately.
    assert execute(database, "briefing", scope, day) == {"created": False}
    with Session(database) as session:
        assert (
            session.get_one(WorkflowRun, ("recommendations", scope, "123")).status
            == "failed"
        )
        assert session.scalar(select(func.count()).select_from(Notification)) == 1


def test_correlated_recruitment_signal_preserves_submission_until_review(
    database,
    posting,  # noqa: F811
):
    from nextmove_ai.applications.schema import ApplicationRow
    from nextmove_ai.applications.service import (
        prepare_application,
        record_manual_submission,
    )

    user, other = create_user(database), create_user(database)
    now = datetime.now(UTC)
    for owner in (user, other):
        prepared = prepare_application(database, owner, posting["id"])
        record_manual_submission(
            database, owner, prepared.id, reviewed_digest=prepared.digest
        )
        with Session(database) as session, session.begin():
            session.get_one(ApplicationRow, prepared.id).updated_at = now - timedelta(
                days=8
            )

    def handler(request):
        shared = _shared(request)
        if shared is not None:
            return shared
        if request.url.path == "/token":
            return _token(request)
        if request.url.path.endswith("/messages"):
            return httpx.Response(200, json={"messages": [{"id": "candidate-1"}]})
        return httpx.Response(
            200,
            json={
                "id": "candidate-1",
                "labelIds": ["Label_83"],
                "internalDate": str(
                    int((now - timedelta(minutes=5)).timestamp() * 1000)
                ),
                "payload": {
                    "headers": [
                        {
                            "name": "Subject",
                            "value": f"Interview invitation for {posting['title']} at {posting['company']}",
                        }
                    ]
                },
            },
        )

    google = _google(handler)
    with google.http:
        connect(database, user, google, _GRANT, label="NextMove")
        assert poll_gmail(database, user, google, now)["stored"] == 1
    assert execute(database, "reminders", str(user), "125") == {"created": 1}
    assert execute(database, "reminders", str(other), "125") == {"created": 1}
    with Session(database) as session:
        signal = session.scalars(select(MailSignal)).one()
        assert signal.application_id is None
        alert = session.get_one(Notification, (user, f"mail:{signal.message_key}"))
        candidate = session.get_one(
            ApplicationRow, UUID(alert.payload["suggested_application_id"])
        )
        assert signal.kind == "interview" and alert.payload["review_required"]
        assert candidate.user_id == user and candidate.state == "reported"
