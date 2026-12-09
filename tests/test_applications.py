"""Local-only Playwright and PostgreSQL tests for assisted applications."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nextmove_ai.applications.models import (
    ApplicantAnswers,
    ApplicationError,
    ResumeUpload,
    State,
)
from nextmove_ai.applications.schema import ApplicationEvent
from nextmove_ai.applications.service import (
    approve_application,
    get_application_history,
    prepare_application,
    record_manual_submission,
    submit_application,
    suggest_field_mapping,
)
from nextmove_ai.applications.targets import FixturePortal, target_from_record
from nextmove_ai.discovery.models import Board, Provider
from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.profile.models import (
    EvidenceReview,
    ProfileInfo,
    ProjectInput,
    ReviewDecision,
)
from nextmove_ai.profile.service import (
    create_user,
    ingest_pdf,
    ingest_project,
    review_evidence,
)
from nextmove_ai.storage.ingestion import ingest
from nextmove_ai.storage.queries import search

_BOARD = Board(
    key="synthetic-apply",
    company="Synthetic Apply Employer",
    provider="greenhouse",
    slug="synthetic-apply",
    board_url="https://job-boards.greenhouse.io/synthetic-apply",
)
_CONTROLS = {
    Provider.GREENHOUSE: (
        'id="application_form"',
        ("first_name", "last_name"),
        "email",
        "phone",
        "resume",
        "motivation",
    ),
    Provider.LEVER: (
        'id="application-form"',
        ("name",),
        "email",
        "phone",
        "resume",
        "comments",
    ),
    Provider.ASHBY: (
        "data-ashby-application-form",
        ("_systemfield_name",),
        "_systemfield_email",
        "_systemfield_phone",
        "_systemfield_resume",
        "motivation",
    ),
}


@pytest.fixture
def portal():
    pytest.importorskip("playwright.sync_api")
    state = {
        "posts": [],
        "gets": [],
        "layout": "initial",
        "challenge": False,
        "confirmation": "confirmed",
        "custom": "",
        "cookies": [],
        "redirect": None,
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _reply(self, body, status=200):
            contents = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(contents)))
            self.send_header("Set-Cookie", "fixture_only=1; Path=/")
            self.end_headers()
            self.wfile.write(contents)

        def do_GET(self):
            state["gets"].append(self.path)
            state["cookies"].append(self.headers.get("Cookie"))
            if state["redirect"]:
                self.send_response(302)
                self.send_header("Location", state["redirect"])
                self.end_headers()
                return
            if state["challenge"]:
                self._reply("<h1>Verify you are human</h1><div data-captcha></div>")
                return
            layout, names, email, phone, resume, motivation = _CONTROLS[
                Provider(self.path.split("/")[1])
            ]
            identifier = self.path.split("/")[2]
            fields = "".join(
                f'<label>{name}<input name="{name}" required></label>' for name in names
            )
            self._reply(
                f'<form {layout} data-job-id="{identifier}" action="submit" method="post" '
                f'enctype="multipart/form-data"><input type="hidden" name="version" value="{escape(state["layout"])}">'
                f'{fields}<label>Email<input type="email" name="{email}" required></label>'
                f'<label>Phone<input type="tel" name="{phone}"></label>'
                f'<label>Resume<input type="file" name="{resume}" required></label>'
                f'<label>Why apply<textarea name="{motivation}"></textarea></label>'
                f'{state["custom"]}<button type="submit">Apply</button></form>'
            )

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            content_type = self.headers["Content-Type"]
            message = BytesParser(policy=policy.default).parsebytes(
                f"Content-Type: {content_type}\r\n\r\n".encode() + raw
            )
            data = {
                part.get_param("name", header="content-disposition"): part.get_payload(
                    decode=True
                )
                for part in message.iter_parts()
            }
            state["posts"].append((self.path, data))
            if state["confirmation"] == "missing":
                self._reply("<h1>Company careers</h1>")
            elif state["confirmation"] == "wrong_job":
                self._reply(
                    f'<div data-application-confirmation data-job-id="{uuid4()}" data-receipt="bad">Received</div>'
                )
            else:
                job = self.path.split("/")[2]
                self._reply(
                    f'<div data-application-confirmation data-job-id="{job}" data-receipt="synthetic-123">Received</div>'
                )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", state
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def posting(database):
    async def seed():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "id": 42,
                            "title": "Python Intern",
                            "absolute_url": "https://job-boards.greenhouse.io/synthetic-apply/jobs/42",
                            "location": {"name": "Bengaluru"},
                            "content": "<p>Required: Python.</p>",
                        }
                    ]
                },
            )
        )
        async with httpx.AsyncClient(transport=transport) as client:
            assert (
                await ingest(database, (_BOARD,), JsonHttpClient(client), "import")
            )[0].status == "ok"

    asyncio.run(seed())
    return search(database, DiscoveryQuery(), status="active")[0]


@pytest.fixture
def applicant(database):
    from tests.test_profile import _pdf

    user = create_user(
        database, ProfileInfo(name="Synthetic Applicant", email="fixture@example.test")
    )
    contents = _pdf("Synthetic Applicant\nProject: Python")
    resume = ingest_pdf(database, user, "resume.pdf", contents)
    project = ingest_project(
        database,
        user,
        ProjectInput(
            title="Synthetic Python project",
            description="I implemented a Python API.",
            contribution_attested=True,
        ),
    )
    review_evidence(
        database,
        user,
        EvidenceReview(
            evidence_id=project.evidence[0].id,
            decision=ReviewDecision.ACCEPTED,
        ),
    )
    return user, ResumeUpload(document_id=resume.id, content=contents)


@pytest.mark.parametrize("provider", list(Provider))
def test_review_then_submit_once_with_exact_resume(
    database, posting, applicant, portal, provider
):
    user, upload = applicant
    origin, observations = portal
    fixture = FixturePortal(origin, provider)
    draft = prepare_application(
        database, user, posting["id"], resume=upload, fixture=fixture
    )
    assert draft.state == State.PREVIEW, draft.preview.issues
    assert "Python" in draft.preview.suggested_answer
    assert observations["posts"] == []
    with pytest.raises(ApplicationError, match="approved preview"):
        submit_application(
            database,
            user,
            draft.id,
            reviewed_digest=draft.digest,
            fixture=fixture,
            resume=upload,
        )
    approval = approve_application(
        database, user, draft.id, reviewed_digest=draft.digest
    )
    assert approval.state == State.APPROVED
    assert observations["posts"] == []
    result = submit_application(
        database,
        user,
        draft.id,
        reviewed_digest=draft.digest,
        fixture=fixture,
        resume=upload,
    )
    assert result.state == State.SUBMITTED, result.issue
    assert result.receipt == "synthetic-123"
    assert len(observations["posts"]) == 1
    assert observations["posts"][0][1][_CONTROLS[provider][4]] == upload.content
    assert observations["cookies"] == [None, None]
    with pytest.raises(ApplicationError, match="approved preview"):
        submit_application(
            database,
            user,
            draft.id,
            reviewed_digest=draft.digest,
            fixture=fixture,
            resume=upload,
        )
    assert len(observations["posts"]) == 1
    assert get_application_history(database, user) == ()
    assert (
        get_application_history(database, user, include_fixtures=True)[0].state
        == State.SUBMITTED
    )
    with Session(database) as session:
        steps = list(
            session.scalars(
                select(ApplicationEvent.state).order_by(ApplicationEvent.id)
            )
        )
    assert steps == ["preview", "approved", "submitting", "submitted"]


def test_manual_handoff_cannot_be_approved_and_history_is_owner_scoped(
    database, posting, applicant
):
    user, upload = applicant
    owner = create_user(database)
    preview = prepare_application(database, user, posting["id"], resume=upload)
    assert preview.state == State.MANUAL
    assert preview.preview.target.provider == Provider.GREENHOUSE
    assert preview.preview.target.form_url is None
    with pytest.raises(ApplicationError, match="not ready"):
        approve_application(database, user, preview.id, reviewed_digest=preview.digest)
    with pytest.raises(ApplicationError, match="unavailable"):
        approve_application(database, owner, preview.id, reviewed_digest=preview.digest)
    assert get_application_history(database, user)[0].state == State.MANUAL
    assert get_application_history(database, owner) == ()
    assert prepare_application(database, user, posting["id"]).id == preview.id
    current = prepare_application(database, user, posting["id"], resume=upload)
    reported = record_manual_submission(
        database, user, current.id, reviewed_digest=current.digest
    )
    assert reported.state == State.REPORTED and reported.receipt is None
    assert get_application_history(database, user)[0].state == State.REPORTED
    with pytest.raises(ApplicationError, match="existing submission"):
        prepare_application(database, user, posting["id"])


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/apply",
        "https://user@jobs.lever.co/path",
        "https://abc.local/path",
        "https://jobs.lever.co:8443/path",
        "javascript:alert(1)",
        "https://jobs.lever.co/path#next",
    ],
)
def test_reject_unsafe_urls(posting, url):
    with pytest.raises(ApplicationError, match="URL"):
        target_from_record(posting | {"application_url": url})


def test_changed_form_or_answers_require_new_approval(
    database, posting, applicant, portal
):
    origin, state = portal
    user, upload = applicant
    fixture = FixturePortal(origin, Provider.LEVER)
    draft = prepare_application(
        database, user, posting["id"], resume=upload, fixture=fixture
    )
    approve_application(database, user, draft.id, reviewed_digest=draft.digest)
    state["layout"] = "updated form"
    result = submit_application(
        database,
        user,
        draft.id,
        reviewed_digest=draft.digest,
        fixture=fixture,
        resume=upload,
    )
    assert result.state == State.PAUSED
    assert "form changed" in result.issue
    modified = prepare_application(
        database,
        user,
        posting["id"],
        resume=upload,
        fixture=fixture,
        answers=ApplicantAnswers(motivation="My reviewed answer"),
    )
    assert modified.id == draft.id and modified.digest != draft.digest
    with pytest.raises(ApplicationError, match="current preview"):
        approve_application(database, user, draft.id, reviewed_digest=draft.digest)
    assert state["posts"] == []


@pytest.mark.parametrize("confirmation", ["missing", "wrong_job"])
def test_uncertain_receipt_is_never_retried(
    database, posting, applicant, portal, confirmation
):
    origin, state = portal
    state["confirmation"] = confirmation
    user, upload = applicant
    fixture = FixturePortal(origin, Provider.ASHBY)
    draft = prepare_application(
        database, user, posting["id"], resume=upload, fixture=fixture
    )
    approve_application(database, user, draft.id, reviewed_digest=draft.digest)
    result = submit_application(
        database,
        user,
        draft.id,
        reviewed_digest=draft.digest,
        fixture=fixture,
        resume=upload,
    )
    assert result.state == State.UNKNOWN
    with pytest.raises(ApplicationError, match="approved preview"):
        submit_application(
            database,
            user,
            draft.id,
            reviewed_digest=draft.digest,
            fixture=fixture,
            resume=upload,
        )
    with pytest.raises(ApplicationError, match="existing submission"):
        prepare_application(
            database, user, posting["id"], resume=upload, fixture=fixture
        )
    assert len(state["posts"]) == 1


def test_pause_for_challenge_required_declaration_or_redirect(
    database, posting, applicant, portal
):
    origin, state = portal
    user, upload = applicant
    fixture = FixturePortal(origin, Provider.GREENHOUSE)
    state["challenge"] = True
    draft = prepare_application(
        database, user, posting["id"], resume=upload, fixture=fixture
    )
    assert draft.state == State.PAUSED and "interaction" in draft.issue
    state["challenge"] = False
    state["custom"] = '<label>Work authorization<input required name="visa"></label>'
    draft = prepare_application(
        database, user, posting["id"], resume=upload, fixture=fixture
    )
    assert draft.state == State.PAUSED and "Work authorization" in draft.issue
    state["custom"] = ""
    state["redirect"] = "/unexpected"
    draft = prepare_application(
        database, user, posting["id"], resume=upload, fixture=fixture
    )
    assert draft.state == State.PAUSED
    assert all(path.endswith("/apply") for path in state["gets"])
    assert state["posts"] == []


def test_two_concurrent_consumers_send_only_one_post(
    database, posting, applicant, portal
):
    origin, state = portal
    user, upload = applicant
    fixture = FixturePortal(origin, Provider.LEVER)
    draft = prepare_application(
        database, user, posting["id"], resume=upload, fixture=fixture
    )
    approve_application(database, user, draft.id, reviewed_digest=draft.digest)

    def submit():
        try:
            return submit_application(
                database,
                user,
                draft.id,
                reviewed_digest=draft.digest,
                fixture=fixture,
                resume=upload,
            ).state
        except ApplicationError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: submit(), range(2)))
    assert outcomes.count(State.SUBMITTED) == 1
    assert len(state["posts"]) == 1


def test_foreign_or_changed_resume_cannot_be_selected(database, posting, applicant):
    user, upload = applicant
    other = create_user(database)
    with pytest.raises(ApplicationError, match="owned by"):
        prepare_application(database, other, posting["id"], resume=upload)
    with pytest.raises(ApplicationError, match="original ingested"):
        prepare_application(
            database,
            user,
            posting["id"],
            resume=ResumeUpload(
                document_id=upload.document_id, content=upload.content + b"x"
            ),
        )


def test_llm_only_suggests_reviewable_contact_mappings(
    database, posting, applicant, portal
):
    origin, state = portal
    user, upload = applicant
    fixture = FixturePortal(origin, Provider.LEVER)
    state["custom"] = (
        '<label>Preferred contact address<input type="email" name="contact_office" required></label>'
        '<label>Work authorization<input name="declaration"></label>'
    )

    class Reasoner:
        async def decide(self, request):
            assert request.context == {
                "label": "Preferred contact address",
                "input_type": "email",
                "allowed_mappings": ("email",),
            }
            return request.output_type(mapping="email"), None

    draft = prepare_application(
        database, user, posting["id"], resume=upload, fixture=fixture
    )
    assert draft.state == State.PAUSED
    with pytest.raises(ApplicationError, match="Review this field manually"):
        asyncio.run(
            suggest_field_mapping(
                database,
                user,
                draft.id,
                field="declaration",
                reasoner=Reasoner(),
                approve_model=True,
            )
        )
    with pytest.raises(ApplicationError, match="requires consent"):
        asyncio.run(
            suggest_field_mapping(
                database,
                user,
                draft.id,
                field="contact_office",
                reasoner=Reasoner(),
                approve_model=False,
            )
        )
    suggestion = asyncio.run(
        suggest_field_mapping(
            database,
            user,
            draft.id,
            field="contact_office",
            reasoner=Reasoner(),
            approve_model=True,
        )
    )
    assert suggestion.mapping == "email"
    revised = prepare_application(
        database,
        user,
        posting["id"],
        resume=upload,
        fixture=fixture,
        answers=ApplicantAnswers(reviewed_contact_fields={"contact_office": "email"}),
    )
    assert revised.state == State.PREVIEW
    assert any(
        item.field == "contact_office" and item.value == "fixture@example.test"
        for item in revised.preview.answers
    )
    assert revised.digest != draft.digest and state["posts"] == []
