"""Translate provider-neutral source records into opportunities."""

import re
from datetime import datetime
from uuid import NAMESPACE_URL, uuid5

from pydantic import HttpUrl

from .categories import additional_requirements, category, inr_pay
from .classification import classify, employment_type, work_mode
from .geography import india_scope, normalize_country, primary_country
from .models import Board, Compensation, Location, Opportunity, Provider, SourcePosting

_PAY_LINE = re.compile(
    r"^\W*(?:base (?:pay|salary)|salary(?: range)?|stipend|compensation(?: range)?|pay range)"
    r"\s*[:–—-]\s*"
    r"(?=[^\n]*?(?:[₹$€£]\s*\d|\b(?:INR|USD|GBP|EUR|Rs\.?)\s*\d|\b\d[\d,.]*\s*(?:INR|USD|LPA)\b))",
    re.IGNORECASE,
)


def normalize(
    board: Board, posting: SourcePosting, api_url: HttpUrl, retrieved_at: datetime
) -> Opportunity:
    employment = employment_type(posting.employment, posting.title)
    locations = tuple(
        Location(name=location.name, country=normalize_country(location.country))
        for location in posting.locations
    )
    mode = work_mode(posting.workplace, tuple(location.name for location in locations))
    description = (posting.description or "").strip() or None
    regions, remote_evidence = india_scope(locations, mode, description)
    stage = classify(posting.title, employment, description, posting.eligibility)
    pay = posting.compensation
    if not pay:
        pay = tuple(
            Compensation(
                description=line.strip(),
                minimum=low,
                maximum=high,
                currency="INR" if low is not None else None,
                interval=interval,
            )
            for line in (description or "").splitlines()
            if _PAY_LINE.search(line)
            for low, high, interval in (inr_pay(line),)
        )

    scope = "eu/" if board.provider == Provider.LEVER and board.lever_eu else ""
    identifier = f"nextmove:opportunity:{board.provider}:{scope}{board.slug}:{posting.external_id}"
    return Opportunity(
        id=uuid5(NAMESPACE_URL, identifier),
        external_id=posting.external_id,
        title=posting.title,
        company=board.company,
        description=description,
        location=locations[0].name if locations else None,
        locations=locations,
        country=primary_country(locations),
        employment_type=employment,
        work_mode=mode,
        compensation=pay,
        required_experience=stage.required_experience,
        eligibility_requirements=stage.requirements,
        application_url=posting.application_url,
        provider=board.provider,
        board_key=board.key,
        board_url=board.board_url,
        source_url=posting.source_url,
        api_url=api_url,
        published_at=posting.published_at,
        retrieved_at=retrieved_at,
        india_locations=regions,
        remote_india_evidence=remote_evidence,
        career_stage=stage.stage,
        fresher_eligible=stage.fresher_eligible,
        classification_evidence=stage.evidence,
        category=category(
            posting.title,
            stage.stage,
            stage.fresher_eligible,
            description,
            positive_pay=any(
                item.minimum is not None and item.minimum > 0 for item in pay
            ),
        ),
        structured_requirements=additional_requirements(description),
    )
