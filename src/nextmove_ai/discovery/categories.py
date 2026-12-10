"""Classify explicit opportunity categories using source evidence."""

import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

Category = Literal[
    "paid-internship",
    "unpaid-internship",
    "internship",
    "fresher",
    "entry-level",
    "off-campus",
    "research-internship",
    "hackathon",
    "technical-competition",
    "fellowship",
    "open-source",
    "apprenticeship",
    "graduate-program",
    "startup",
    "job",
]

_RULES = (
    ("research-internship", r"\bresearch (?:intern|internship)\b"),
    ("hackathon", r"\bhackathon\b"),
    ("technical-competition", r"\b(?:coding contest|technical competition)\b"),
    ("fellowship", r"\bfellowship\b"),
    ("open-source", r"\bopen[- ]source (?:program(?:me)?|mentorship)\b"),
    ("apprenticeship", r"\bapprentice(?:ship)?\b"),
    (
        "graduate-program",
        r"\bgraduate (?:engineering |engineer )?(?:trainee|program(?:me)?)\b",
    ),
    ("off-campus", r"\boff[- ]campus (?:recruitment|hiring|drive)\b"),
    ("startup", r"\bstartup opportunit(?:y|ies)\b"),
)


def category(
    title: str,
    stage: str,
    fresher: bool | None,
    description: str | None,
    *,
    positive_pay: bool = False,
) -> Category:
    for kind, pattern in _RULES:
        if re.search(pattern, title, re.I):
            return kind
    if stage == "internship":
        compensation_text = f"{title}\n{description or ''}"
        if re.search(
            r"\b(?:unpaid internship|stipend\s*:\s*(?:none|nil|unpaid))\b",
            compensation_text,
            re.I,
        ):
            return "internship" if positive_pay else "unpaid-internship"
        if positive_pay or re.search(
            r"\bpaid internship\b|\bstipend\s*:\s*(?:₹|INR\s*)\s*[1-9]",
            compensation_text,
            re.I,
        ):
            return "paid-internship"
        return "internship"
    return "fresher" if fresher else "entry-level" if stage == "entry-level" else "job"


class ListingRequirements(BaseModel):
    graduation_years: tuple[int, ...] = ()
    duration: str | None = None
    application_deadline: date | None = None


def additional_requirements(text: str | None) -> ListingRequirements:
    text = text or ""
    years = {
        int(year)
        for qualifier in re.findall(
            r"\b(?:graduation years?|class of|graduating in|passing out in|batch of)\s*[:–-]?\s*(20\d{2}(?:\s*(?:,|or|and|/)\s*20\d{2})*)",
            text,
            re.I,
        )
        for year in re.findall(r"20\d{2}", qualifier)
    }
    duration = re.search(
        r"\b(?:internship )?duration\s*:\s*(\d{1,2}\s*(?:weeks?|months?))\b", text, re.I
    )
    deadline = re.search(
        r"\b(?:apply by|application deadline)\s*:?\s*(\d{4}-\d{2}-\d{2})\b", text, re.I
    )
    closing_date = None
    if deadline:
        try:
            closing_date = date.fromisoformat(deadline[1])
        except ValueError:
            pass
    return ListingRequirements(
        graduation_years=tuple(sorted(years)),
        duration=duration[1] if duration else None,
        application_deadline=closing_date,
    )


def inr_pay(line: str) -> tuple[Decimal | None, Decimal | None, str | None]:
    amount = re.search(
        r"(?:₹|INR\s*|Rs\.\s*)([0-9][0-9,]*(?:\.[0-9]+)?)(?:\s*(?:[-–—]|to)\s*(?:₹|INR\s*|Rs\.\s*)?([0-9][0-9,]*(?:\.[0-9]+)?))?",
        line,
        re.I,
    )
    period = re.search(
        r"(?:\bper\s+|/\s*)(month|annum|year)\b|\b(monthly|annual|annually)\b",
        line,
        re.I,
    )
    if (
        not amount
        or re.search(r"\b(?:lakhs?|crores?|lpa)\b", line, re.I)
        or re.match(r"\s*[kK]\b", line[amount.end() :])
    ):
        return None, None, None
    low = Decimal(amount[1].replace(",", ""))
    high = Decimal(amount[2].replace(",", "")) if amount[2] else low
    interval = None
    if period:
        interval = (
            "month" if (period[1] or period[2]).lower().startswith("month") else "year"
        )
    return (low, high, interval) if high >= low else (None, None, interval)
