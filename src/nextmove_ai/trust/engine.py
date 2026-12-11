"""Deterministic trust and quality rules over explicit observations."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import urljoin
from uuid import UUID

from nextmove_ai.storage.identity import application_url_key, normalized_text

from . import content
from .models import (
    Assessment,
    Category,
    EmployerReference,
    Finding,
    Result,
    Severity,
    Source,
    Strength,
    TrustInput,
    TrustPolicy,
)
from .provenance import ATS_HOSTS, Scope, scope_for
from .urls import Observation, UnsafeURL, host_of, parse_https

RULE_VERSION = "trust-quality-v2"
_RISK_RULES = {
    "employer_website",
    "application_domain",
    "suspicious_redirects",
    "upfront_fees",
    "certificate_selling",
    "unrealistic_compensation",
    "misleading_role",
}


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in {"a", "iframe"}:
            return
        value = dict(attrs).get("href" if tag == "a" else "src")
        if value and len(value) <= 2048:
            self.links.append(value)


def _has_board_link(observation: Observation, scope: Scope) -> bool:
    if not observation.html or not observation.hops:
        return False
    parser = _Links()
    parser.feed(observation.html)
    for value in parser.links:
        try:
            if scope.career_link_matches(urljoin(observation.hops[-1], value)):
                return True
        except ValueError:
            continue
    return False


def duplicate_index(listings: Iterable[TrustInput]) -> dict[UUID, tuple[str, ...]]:
    by_link = defaultdict(list)
    by_content = defaultdict(list)
    for listing in listings:
        if host_of(listing.application_url):
            by_link[application_url_key(listing.application_url)].append(listing)
        text = normalized_text(listing.description or "")
        if (
            content.employer_named(listing.company)
            and listing.location
            and len(text) >= 120
        ):
            fingerprint = tuple(
                normalized_text(item)
                for item in (
                    listing.company,
                    listing.title,
                    listing.location,
                )
            ) + (text,)
            by_content[fingerprint].append(listing)
    matches = defaultdict(set)
    for groups, reason in (
        (by_link, "Same normalized application URL"),
        (by_content, "Same employer, title, location and substantial description"),
    ):
        for group in groups.values():
            if len(group) > 1:
                for item in group:
                    for other in group:
                        if item.id != other.id:
                            matches[item.id].add(
                                f"{reason}: {other.title[:100]} ({other.id})"
                            )
    return {key: tuple(sorted(value)[:5]) for key, value in matches.items()}


def has_risk_warning(report: Assessment) -> bool:
    """Evaluation target for content or destination risk, excluding age and completeness."""
    return any(
        check.check_id in _RISK_RULES and check.result == Result.WARNING
        for check in report.trust
    )


def _quality(listing: TrustInput, now: datetime, scope: Scope) -> tuple[Finding, ...]:
    description = listing.description or ""
    lines = content.excerpts(description)
    metadata = Source(kind="catalogue", url=listing.source_url)
    text = Source(kind="listing_content", url=listing.source_url)
    employer = (
        (listing.company.strip()[:200], scope.employer.website)
        if content.employer_named(listing.company)
        and scope.employer
        and not scope.employer_name_mismatch(listing.company)
        else ()
    )
    responsibilities = content.responsibilities(description)
    pay = content.stipend(listing, lines)
    eligibility = content.eligibility(listing, lines)
    signals = (
        (
            "employer_information",
            employer,
            metadata,
            True,
            Result.UNAVAILABLE,
            "The catalogue names the employer and has a matching official-domain reference.",
            "An identifiable employer and an independently sourced employer website could not both be established.",
            (f"Employer field: {listing.company.strip()[:200]}",)
            if listing.company.strip()
            else (),
        ),
        (
            "responsibility_specificity",
            responsibilities,
            text,
            True,
            Result.REVIEW if description.strip() else Result.UNAVAILABLE,
            "The listing describes a concrete task or deliverable.",
            "The available text provides no responsibility-specific action and deliverable that the rules can recognize.",
            lines[:1],
        ),
        (
            "stipend_disclosure",
            pay,
            text,
            content.is_internship(listing),
            Result.UNAVAILABLE,
            "An amount, range, or explicit unpaid arrangement is disclosed.",
            "Comparable stipend information is missing from the text and structured pay fields.",
            (),
        ),
        (
            "eligibility_disclosure",
            eligibility,
            text,
            True,
            Result.UNAVAILABLE,
            "The posting states at least one applicant requirement.",
            "The available text and source fields do not identify a concrete applicant requirement.",
            (),
        ),
    )
    return tuple(
        Finding(
            check_id=check,
            category=Category.QUALITY,
            source=source,
            timestamp=now,
            evidence=evidence
            if applicable and evidence
            else context
            if applicable
            else (),
            result=Result.CONFIRMED if applicable and evidence else absent,
            explanation=positive
            if applicable and evidence
            else negative
            if applicable
            else "The stipend-disclosure check applies to internships.",
            severity=Severity.INFO if evidence or not applicable else Severity.LOW,
            strength=Strength.MODERATE if applicable and evidence else Strength.NONE,
            applicable=applicable,
        )
        for check, evidence, source, applicable, absent, positive, negative, context in signals
    )


def quality_findings(listing: TrustInput, now: datetime) -> tuple[Finding, ...]:
    """Network-free completeness evidence for ranking."""
    return _quality(listing, now, scope_for(listing))


def quality_score(findings: tuple[Finding, ...]) -> float:
    applicable = [finding for finding in findings if finding.applicable]
    return (
        sum(finding.result == Result.CONFIRMED for finding in applicable)
        / len(applicable)
        if applicable
        else 0.0
    )


def assess(
    listing: TrustInput,
    *,
    at: datetime | None = None,
    policy: TrustPolicy | None = None,
    employer: EmployerReference | None = None,
    duplicates: tuple[str, ...] | None = None,
    career_probe: Observation | None = None,
    application_probe: Observation | None = None,
) -> Assessment:
    """Interpret the evidence supplied by storage and the optional guarded probe."""
    now = at if at is not None else datetime.now(UTC)
    if now.utcoffset() is None:
        raise ValueError("Assessment timestamps must be timezone-aware.")
    policy = policy or TrustPolicy()
    scope = scope_for(listing, employer)
    findings = []
    metadata = Source(kind="catalogue", url=listing.source_url)
    text = Source(kind="listing_content", url=listing.source_url)
    destination = Source(kind="application_url", url=listing.application_url)
    directory = Source(
        kind="employer_career_page",
        url=scope.employer.careers_url if scope.employer else None,
    )

    def add(
        check: str,
        outcome: Result,
        why: str,
        source: Source,
        data: tuple[str, ...] = (),
        severity: Severity = Severity.INFO,
        strength: Strength = Strength.NONE,
        *,
        applicable: bool = True,
    ) -> None:
        findings.append(
            Finding(
                check_id=check,
                category=Category.TRUST,
                evidence=data,
                source=source,
                severity=severity,
                strength=strength,
                timestamp=now,
                result=outcome,
                explanation=why,
                applicable=applicable,
            )
        )

    provenance = tuple(
        f"{item.provider}/{item.board}: {item.external_id} ({item.api_url})"
        for item in scope.attributions
    )
    conflicts = tuple(
        item.source_url
        for item in scope.attributions
        if item.source_url
        and host_of(item.source_url) in ATS_HOSTS
        and not Scope((item,), None).matches(item.source_url)
    )
    if conflicts:
        add(
            "source_provenance",
            Result.REVIEW,
            "One or more original posting links disagree with their recorded ATS identity.",
            metadata,
            conflicts,
            Severity.MEDIUM,
            Strength.STRONG,
        )
    elif scope.attributions:
        add(
            "source_provenance",
            Result.CONFIRMED,
            "Stored posting IDs and board paths agree with supported public ATS endpoints.",
            metadata,
            provenance,
            strength=Strength.STRONG,
        )
    else:
        add(
            "source_provenance",
            Result.REVIEW if listing.sources else Result.UNAVAILABLE,
            "A consistent board, API endpoint, and original listing identifier could not be established.",
            metadata,
            tuple(item.board_url for item in listing.sources if item.board_url),
        )

    if not scope.employer:
        add(
            "employer_website",
            Result.UNAVAILABLE,
            "The directory has no official website reference for this board.",
            directory,
        )
    elif content.employer_named(listing.company) and scope.employer_name_mismatch(
        listing.company
    ):
        add(
            "employer_website",
            Result.WARNING,
            "The listed employer name conflicts with the curated names for this ATS tenant.",
            directory,
            (listing.company, *scope.employer.employer_names),
            Severity.HIGH,
            Strength.STRONG,
        )
    elif career_probe and _has_board_link(career_probe, scope):
        add(
            "employer_website",
            Result.CONFIRMED,
            "The fetched employer careers page links to the same ATS tenant.",
            directory,
            (scope.employer.website, scope.employer.board_url),
            strength=Strength.STRONG,
        )
    elif scope.employer.recorded_career_link:
        ref = scope.employer.link_evidence_url or scope.employer.careers_url
        add(
            "employer_website",
            Result.CONFIRMED,
            "The curated directory records an employer-site link to this board. The link may be historical.",
            Source(kind="curated_employer_directory", url=ref),
            (scope.employer.website, scope.employer.board_url),
            strength=Strength.MODERATE,
        )
    else:
        add(
            "employer_website",
            Result.REVIEW,
            "The employer website is documented. A link to the same ATS tenant has not been corroborated.",
            directory,
            (scope.employer.website,),
            Severity.LOW,
            Strength.LIMITED,
        )

    availability = tuple(
        filter(
            None,
            (
                f"Stored status: {listing.status}." if listing.status else None,
                f"Last positive observation: {listing.last_seen_at.isoformat()}."
                if listing.last_seen_at
                else None,
                f"Last board check: {listing.last_checked_at.isoformat()}."
                if listing.last_checked_at
                else None,
                f"Source application deadline: {listing.application_deadline.isoformat()}."
                if listing.application_deadline
                else None,
                f"Application endpoint HTTP {application_probe.status}."
                if application_probe and application_probe.status
                else None,
            ),
        )
    )
    if listing.status == "unavailable":
        add(
            "listing_availability",
            Result.WARNING,
            "The catalogue marks this listing unavailable after its source checks.",
            metadata,
            availability,
            Severity.MEDIUM,
            Strength.STRONG,
        )
    elif listing.application_deadline and listing.application_deadline <= now:
        add(
            "listing_availability",
            Result.WARNING,
            "The preferred source's stated application deadline has passed. Other attributions may differ.",
            metadata,
            availability,
            Severity.MEDIUM,
            Strength.STRONG,
        )
    elif (
        application_probe
        and application_probe.status in {404, 410}
        and not application_probe.diagnostic
    ):
        add(
            "listing_availability",
            Result.WARNING,
            "The application endpoint returned a not-found or gone response.",
            destination,
            availability,
            Severity.MEDIUM,
            Strength.STRONG,
        )
    elif application_probe and (
        application_probe.diagnostic
        or application_probe.blocked
        or application_probe.status is not None
        and application_probe.status >= 400
    ):
        add(
            "listing_availability",
            Result.REVIEW,
            "The application endpoint could not be verified from this response. Stored observations remain available.",
            destination,
            availability
            + ((application_probe.diagnostic,) if application_probe.diagnostic else ()),
            Severity.LOW,
            Strength.LIMITED,
        )
    elif listing.status == "active" and listing.last_seen_at is not None:
        add(
            "listing_availability",
            Result.CONFIRMED,
            "At least one catalogue attribution was positively observed; application acceptance may change.",
            metadata,
            availability,
            strength=Strength.MODERATE,
        )
    else:
        add(
            "listing_availability",
            Result.UNAVAILABLE,
            "The catalogue has no conclusive observation of availability.",
            metadata,
            availability,
        )

    stale = (
        listing.last_seen_at < now - timedelta(days=policy.stale_after_days)
        if listing.last_seen_at
        else listing.stale
    )
    if stale is None:
        add(
            "listing_freshness",
            Result.UNAVAILABLE,
            "No comparable freshness observation is available.",
            metadata,
        )
    else:
        add(
            "listing_freshness",
            Result.WARNING if stale else Result.CONFIRMED,
            f"{'No positive observation within' if stale else 'Positive observation within'} {policy.stale_after_days} days.",
            metadata,
            availability,
            Severity.LOW if stale else Severity.INFO,
            Strength.STRONG if listing.last_seen_at else Strength.MODERATE,
        )

    if not listing.application_url:
        add(
            "application_domain",
            Result.UNAVAILABLE,
            "The record has no application URL.",
            destination,
        )
    else:
        try:
            parts = parse_https(listing.application_url)
        except UnsafeURL as exc:
            add(
                "application_domain",
                Result.WARNING,
                "The application URL violates the outbound URL safety rules.",
                destination,
                (str(exc),),
                Severity.HIGH,
                Strength.STRONG,
            )
        else:
            host = parts.hostname or ""
            if scope.matches(listing.application_url):
                add(
                    "application_domain",
                    Result.CONFIRMED,
                    "The destination uses the documented employer host or exact attributed ATS listing.",
                    destination,
                    (host,),
                    strength=Strength.STRONG,
                )
            elif host in ATS_HOSTS and scope.attributions:
                add(
                    "application_domain",
                    Result.WARNING,
                    "The application link points to an ATS tenant or listing ID different from the stored attributions.",
                    destination,
                    (host, *provenance),
                    Severity.HIGH,
                    Strength.STRONG,
                )
            else:
                add(
                    "application_domain",
                    Result.REVIEW,
                    "The destination is outside the corroborated employer and posting scope. A third-party link may need independent confirmation.",
                    destination,
                    (host,),
                    Severity.MEDIUM,
                    Strength.MODERATE,
                )

    if application_probe is None:
        add(
            "suspicious_redirects",
            Result.UNAVAILABLE,
            "No live redirect observation was requested.",
            destination,
        )
    elif application_probe.blocked or (
        len(application_probe.hops) > 1
        and not scope.matches(application_probe.hops[-1])
    ):
        add(
            "suspicious_redirects",
            Result.WARNING,
            "A redirect crossed an approved boundary or led outside the attributed posting scope.",
            destination,
            (
                *application_probe.hops,
                application_probe.blocked or "Final posting scope does not match.",
            ),
            Severity.HIGH,
            Strength.STRONG,
        )
    elif application_probe.diagnostic:
        add(
            "suspicious_redirects",
            Result.REVIEW,
            "The redirect observation could not be completed.",
            destination,
            (*application_probe.hops, application_probe.diagnostic),
            Severity.LOW,
            Strength.LIMITED,
        )
    else:
        add(
            "suspicious_redirects",
            Result.CONFIRMED,
            "The observed request stayed within approved destinations.",
            destination,
            application_probe.hops,
            strength=Strength.MODERATE,
        )

    lines = content.excerpts(listing.description)
    if not lines:
        for check, subject in (
            ("upfront_fees", "fee requests"),
            ("certificate_selling", "certificate selling"),
            ("misleading_role", "a role description mismatch"),
        ):
            add(
                check,
                Result.UNAVAILABLE,
                f"No description text is available to check for {subject}.",
                text,
            )
    else:
        outcome, quotes, why, severity, strength = content.fee_signal(lines)
        add("upfront_fees", outcome, why, text, quotes, severity, strength)
        sale = content.certificate_sale(lines)
        add(
            "certificate_selling",
            Result.WARNING if sale else Result.CONFIRMED,
            "The listing ties a certificate to payment or lack of work."
            if sale
            else "No configured certificate-sale pattern matched the inspected text.",
            text,
            sale,
            Severity.HIGH if sale else Severity.INFO,
            Strength.MODERATE if sale else Strength.LIMITED,
        )
        mismatch = (
            content.misleading_role(lines) if content.is_internship(listing) else ()
        )
        add(
            "misleading_role",
            Result.WARNING if mismatch else Result.CONFIRMED,
            "The internship label conflicts with text describing a course or a certificate without work."
            if mismatch
            else "No configured internship-label contradiction matched the inspected text.",
            text,
            mismatch,
            Severity.HIGH if mismatch else Severity.INFO,
            Strength.STRONG if mismatch else Strength.LIMITED,
            applicable=content.is_internship(listing),
        )

    if not content.is_internship(listing):
        add(
            "unrealistic_compensation",
            Result.UNAVAILABLE,
            "The configured INR comparison applies to internships.",
            text,
            applicable=False,
        )
    else:
        pay, promise, compared = content.exceptional_pay(
            listing, lines, policy.exceptional_monthly_inr
        )
        if pay:
            add(
                "unrealistic_compensation",
                Result.WARNING if promise else Result.REVIEW,
                f"The advertised pay is at least INR {policy.exceptional_monthly_inr:,} per month."
                + (
                    " The same passage uses promotional or guarantee language."
                    if promise
                    else " The amount merits an independent check."
                ),
                text,
                pay,
                Severity.MEDIUM if promise else Severity.LOW,
                Strength.MODERATE,
            )
        elif compared:
            add(
                "unrealistic_compensation",
                Result.CONFIRMED,
                "The comparable monthly INR figures do not meet the configured exceptional-pay threshold.",
                text,
                compared,
                strength=Strength.MODERATE,
            )
        elif content.stipend(listing, lines):
            add(
                "unrealistic_compensation",
                Result.REVIEW,
                "Pay terms are disclosed, but the rule could not establish a comparable monthly INR amount.",
                text,
                strength=Strength.LIMITED,
            )
        else:
            add(
                "unrealistic_compensation",
                Result.UNAVAILABLE,
                "There is no usable compensation claim to compare.",
                text,
            )

    if duplicates:
        add(
            "duplicate_listing",
            Result.REVIEW,
            "Other canonical records share the application link or substantial listing text. Check whether these are separate roles or copies.",
            metadata,
            duplicates,
            Severity.LOW,
            Strength.MODERATE,
        )
    elif len(scope.attributions) > 1:
        add(
            "duplicate_listing",
            Result.CONFIRMED,
            "The catalogue already associates multiple source records with this canonical listing.",
            metadata,
            provenance,
            strength=Strength.STRONG,
        )
    elif duplicates is not None:
        add(
            "duplicate_listing",
            Result.CONFIRMED,
            "The compared catalogue has no other record with the same link or strong text identity.",
            metadata,
            strength=Strength.LIMITED,
        )
    else:
        add(
            "duplicate_listing",
            Result.UNAVAILABLE,
            "No catalogue comparison was provided.",
            metadata,
        )
    quality = _quality(listing, now, scope)
    return Assessment(
        opportunity_id=listing.id,
        rule_version=RULE_VERSION,
        checked_at=now,
        trust=tuple(findings),
        quality=quality,
        quality_score=quality_score(quality),
    )
