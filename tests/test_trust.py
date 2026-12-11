"""Trust checks over synthetic listings, with no network requests in tests."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import SplitResult
from uuid import uuid4

import pytest

from nextmove_ai.discovery.models import EmploymentType
from nextmove_ai.trust.engine import assess, duplicate_index, has_risk_warning
from nextmove_ai.trust.evaluate import Dataset, evaluate
from nextmove_ai.trust.models import Attribution, EmployerReference, Result, TrustInput
from nextmove_ai.trust.provenance import scope_for
from nextmove_ai.trust.urls import (
    Observation,
    Response,
    UnsafeURL,
    parse_https,
    probe_url,
)

_NOW = datetime(2026, 12, 8, tzinfo=UTC)
_BOARD = "https://jobs.lever.co/synthetic-trust-test"
_JOB = f"{_BOARD}/posting-id"
_CAREERS = "https://employer.example.test/careers"
_WEBSITE = "https://employer.example.test/"
_REFERENCE = EmployerReference(
    board_url=_BOARD,
    website=_WEBSITE,
    careers_url=_CAREERS,
    employer_names=("Synthetic Engineering",),
    recorded_career_link=False,
)
_TEXT = (
    "Responsibilities:\nBuild an inventory API and design regression tests for order validation.\n"
    "Eligibility: Candidates must be enrolled in an engineering degree.\n"
    "Stipend: INR 25,000 per month."
)
_HOST = "employer.example.test"
_ALLOWED = frozenset({_HOST})
_PUBLIC = "93.184.216.34"


def _item(**updates) -> TrustInput:
    original = {
        "id": uuid4(),
        "title": "Engineering Intern",
        "company": "Synthetic Engineering",
        "description": _TEXT,
        "employment_type": EmploymentType.INTERNSHIP,
        "source_url": _JOB,
        "application_url": f"{_JOB}/apply",
        "status": "active",
        "location": "Bengaluru",
        "last_seen_at": _NOW - timedelta(days=1),
        "last_checked_at": _NOW,
        "sources": (
            Attribution(
                provider="lever",
                board="synthetic-trust-test",
                external_id="posting-id",
                source_url=_JOB,
                board_url=_BOARD,
                api_url="https://api.lever.co/v0/postings/synthetic-trust-test",
            ),
        ),
    }
    return TrustInput.model_validate(original | updates)


def _checks(report):
    return {item.check_id: item for item in (*report.trust, *report.quality)}


def test_confirmed_official_link_and_ats_provenance():
    career = Observation((_CAREERS,), 200, html=f'<a href="{_BOARD}">Jobs</a>')
    app = Observation((f"{_JOB}/apply",), 200)
    result = assess(
        _item(),
        at=_NOW,
        employer=_REFERENCE,
        career_probe=career,
        application_probe=app,
        duplicates=(),
    )
    checks = _checks(result)
    for name in (
        "employer_website",
        "source_provenance",
        "application_domain",
        "suspicious_redirects",
        "listing_availability",
        "listing_freshness",
        "duplicate_listing",
    ):
        assert checks[name].result == Result.CONFIRMED
    assert result.quality_score == 1
    assert all(
        check.timestamp == _NOW and check.source.kind and check.explanation
        for check in checks.values()
    )
    assert not has_risk_warning(result)


def test_employer_name_and_same_host_tenant_are_checked_independently():
    item = _item(
        company="Different Company",
        application_url="https://jobs.lever.co/different-tenant/posting-id/apply",
    )
    result = assess(item, at=_NOW, employer=_REFERENCE)
    checks = _checks(result)
    assert checks["employer_website"].result == Result.WARNING
    assert checks["application_domain"].result == Result.WARNING
    assert checks["employer_information"].result == Result.UNAVAILABLE


def test_missing_information_only_generates_visible_unknowns():
    result = assess(
        _item(
            company="Confidential",
            description=None,
            sources=(),
            source_url=None,
            application_url=None,
            last_seen_at=None,
            last_checked_at=None,
            status=None,
        ),
        at=_NOW,
    )
    assert result.quality_score == 0
    assert all(item.result == Result.UNAVAILABLE for item in result.quality)
    assert not has_risk_warning(result)


def test_closed_and_explicit_deadline_are_distinguished_from_transient_failures():
    expired = assess(_item(application_deadline=_NOW - timedelta(days=1)), at=_NOW)
    assert _checks(expired)["listing_availability"].result == Result.WARNING
    assert "deadline has passed" in _checks(expired)["listing_availability"].explanation
    closed = assess(
        _item(status="unavailable", last_seen_at=_NOW - timedelta(days=20)), at=_NOW
    )
    assert _checks(closed)["listing_freshness"].result == Result.WARNING
    assert not has_risk_warning(closed)
    for probe in (
        Observation(status=403),
        Observation(status=500),
        Observation(diagnostic="timed out"),
    ):
        waiting = assess(_item(), at=_NOW, application_probe=probe)
        assert _checks(waiting)["listing_availability"].result == Result.REVIEW


def test_duplicate_canonical_candidates_do_not_become_fraud_signals():
    base = _item()
    related = _item(application_url=f"{_JOB}/apply?utm_source=reposting")
    matches = duplicate_index((base, related))
    report = assess(base, at=_NOW, duplicates=matches[base.id])
    assert _checks(report)["duplicate_listing"].result == Result.REVIEW
    assert str(related.id) in _checks(report)["duplicate_listing"].evidence[0]
    assert not has_risk_warning(report)


@pytest.mark.parametrize(
    ("addition", "check", "expected"),
    [
        (
            "No application fee is charged. Training fees are optional.",
            "upfront_fees",
            Result.CONFIRMED,
        ),
        ("Security deposit is optional.", "upfront_fees", Result.CONFIRMED),
        (
            "Pay a refundable security deposit before joining.",
            "upfront_fees",
            Result.WARNING,
        ),
        (
            "No refund of the INR 500 mandatory registration fee.",
            "upfront_fees",
            Result.WARNING,
        ),
        (
            "We pay a stipend and provide a certificate after work.",
            "certificate_selling",
            Result.CONFIRMED,
        ),
        (
            "Pay INR 500 to receive a certificate without doing any work.",
            "certificate_selling",
            Result.WARNING,
        ),
        (
            "Guaranteed stipend of INR 3 lakh per month without an interview.",
            "unrealistic_compensation",
            Result.WARNING,
        ),
        ("Stipend: INR 300,000 per month.", "unrealistic_compensation", Result.REVIEW),
        (
            "This is a paid course, not an internship.",
            "misleading_role",
            Result.WARNING,
        ),
    ],
)
def test_content_signals(addition, check, expected):
    report = assess(_item(description=f"{_TEXT}\n{addition}"), at=_NOW)
    assert _checks(report)[check].result == expected


@pytest.mark.parametrize(
    "url",
    [
        "http://employer.example.test/careers",
        "file:///sample-document",
        "https://127.0.0.1/",
        "https://[::1]/",
        "https://employer.example.test:8443/",
        "https://username@employer.example.test/",
        "https://employer.example.test/white space",
        "https://subdomain.local/",
    ],
)
def test_unsafe_url_formats_fail_closed(url):
    with pytest.raises(UnsafeURL):
        parse_https(url)


@pytest.mark.parametrize(
    "answers",
    [
        ("127.0.0.1",),
        ("10.0.0.2",),
        ("169.254.0.24",),
        ("100.64.0.10",),
        ("::1",),
        ("::ffff:8.8.8.8",),
        ("64:ff9b::808:808",),
        ("224.0.0.1",),
        (_PUBLIC, "192.168.0.3"),
    ],
)
def test_nonpublic_mixed_and_transition_dns_answers_never_connect(answers):
    def unexpected(*args):
        pytest.fail("A blocked address reached the transport.")

    result = probe_url(
        _CAREERS, _ALLOWED, resolver=lambda host: answers, request=unexpected
    )
    assert result.blocked
    assert result.status is None


def test_redirect_is_revalidated_and_never_resolves_an_unapproved_host():
    resolutions = []
    requests = []

    def resolve(host):
        resolutions.append(host)
        return (_PUBLIC,)

    def request(
        parts: SplitResult, address: str, timeout: float, read_html: bool
    ) -> Response:
        requests.append((parts.hostname, address))
        return Response(302, "https://unrelated.example.test/handoff")

    result = probe_url(_CAREERS, _ALLOWED, resolver=resolve, request=request)
    assert result.blocked
    assert resolutions == [_HOST]
    assert requests == [(_HOST, _PUBLIC)]


def test_same_approved_hostname_still_checks_each_new_dns_answer():
    addresses = iter([(_PUBLIC,), ("192.168.0.3",)])
    connected = []

    def request(parts, address, timeout, read_html):
        connected.append(address)
        return Response(302, "/next")

    result = probe_url(
        _CAREERS, _ALLOWED, resolver=lambda host: next(addresses), request=request
    )
    assert result.blocked
    assert connected == [_PUBLIC]


def test_redirect_to_different_posting_in_same_ats_host_is_blocked_before_connecting():
    scope = scope_for(_item(), _REFERENCE)
    calls = []

    def request(parts, address, timeout, read_html):
        calls.append(parts.path)
        return Response(302, "/different-tenant/other-job/apply")

    result = probe_url(
        f"{_JOB}/apply",
        scope.allowed_hosts,
        url_allowed=scope.matches,
        resolver=lambda host: (_PUBLIC,),
        request=request,
    )
    assert result.blocked
    assert len(calls) == 1


def test_redirect_limit_and_sensitive_query_redaction():
    calls = []

    def request(parts, address, timeout, read_html):
        calls.append(parts.query)
        return Response(302, "/careers?marker=example")

    result = probe_url(
        _CAREERS + "?marker=example",
        _ALLOWED,
        resolver=lambda host: (_PUBLIC,),
        request=request,
    )
    assert len(calls) == 4
    assert result.diagnostic == "Redirect limit reached."
    assert all("?" not in hop for hop in result.hops)


def test_labelled_dataset_handles_quoted_warning_and_payment_in_kind():
    path = Path(__file__).parent.parent / "evaluation" / "phase5_listings.json"
    result = evaluate(Dataset.model_validate_json(path.read_bytes()))
    assert result["dataset_size"] == 26
    assert result["suspicious_warning_detection"]["false_positives"] == 0
    assert result["suspicious_warning_detection"]["false_negatives"] == 0
    assert result["quality_gap_detection"]["true_positives"] == 6
