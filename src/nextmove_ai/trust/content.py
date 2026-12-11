"""Conservative text evidence for hiring terms and listing completeness."""

import re
from decimal import Decimal

from nextmove_ai.discovery.models import EmploymentType

from .models import Result, Severity, Strength, TrustInput

_FEE = re.compile(
    r"\b(?:(?:(?:application|registration|training|placement|joining|onboarding) (?:fees?|charges?))"
    r"|(?:refundable )?security deposit|joining deposit)\b",
    re.I,
)
_AMOUNT = re.compile(
    r"(?:₹\s*|\bINR\s*|\bRs\.?\s*)(\d[\d,]*(?:\.\d+)?)\s*(lakh(?:s)?|lac(?:s)?)?", re.I
)
_FEE_ACTION = re.compile(
    r"\b(?:pay|payment|transfer|send|must|required|mandatory|upfront|before joining|before applying)\b",
    re.I,
)
_NEGATED_FEE = re.compile(
    r"\b(?:no|without|zero)\s+(?:(?:upfront|mandatory|application|registration|training|security)\s+){0,4}(?:fees?|charges?|deposit)\b"
    r"|\b(?:never|do not|don't|will not|won't)\b.{0,28}\b(?:ask|pay|charge|collect)\b.{0,26}\b(?:fees?|charges?|deposit|payment)\b"
    r"|\b(?:fee|fees|charges?|deposit)\b.{0,30}\b(?:waived|optional|not required|not charged)\b"
    r"|\b(?:do not|don't|will not|won't)\s+(?:ask|pay|transfer|charge|collect)\b"
    r"|\b(?:employer|company|we)\s+(?:covers?|pays?)\b"
    r"|\boptional\s+(?:application|registration|training|placement|joining|onboarding)\s+(?:fee|charge)s?\b",
    re.I,
)
_WARNING_EXAMPLE = re.compile(
    r"""^(?:an? )?(?:example of (?:a )?(?:fraudulent|scam) message|scam example|fraud alert)\b[^"'“‘]{0,90}["'“‘]""",
    re.I,
)
_GIFT_REQUEST = re.compile(
    r"\b(?:send|buy|transfer|purchase)\b.{0,75}\b(?:gift (?:card|voucher)|prepaid voucher)\b",
    re.I,
)
_RECRUITMENT = re.compile(
    r"\b(?:joining letter|offer letter|application|before joining|recruiter|interview)\b",
    re.I,
)
_CERTIFICATE = re.compile(r"\bcertificat(?:e|es|ion)\b", re.I)
_CERTIFICATE_SALE = re.compile(
    r"\b(?:buy|purchase)\b.{0,30}\bcertificat(?:e|es|ion)\b"
    r"|\bcertificat(?:e|es|ion)\b.{0,32}\b(?:costs?|for a fee|for a charge|price|package fee)\b"
    r"|\bcertificat(?:e|es|ion)\b.{0,32}\bfor\s+(?:₹|INR|Rs\.?)\s*\d"
    r"|\b(?:pay|payment|fee)\b.{0,45}\b(?:get|receive|unlock|buy|purchase)\b.{0,20}\bcertificat(?:e|es|ion)\b"
    r"|\b(?:without (?:doing (?:any )?|completing (?:any )?)?(?:work|tasks|attendance)|no work required)\b",
    re.I,
)
_CERTIFICATE_LEGIT = re.compile(
    r"\b(?:provided free|free of charge|no charge|reimbursement|reimbursed|exam fees? covered)\b",
    re.I,
)
_PROMISE = re.compile(
    r"\b(?:guaranteed|guarantee|unlimited|instant(?:ly)?|earn up to|without (?:work|interview)|no skills needed)\b",
    re.I,
)
_MONTHLY = re.compile(r"\b(?:per[- ]month|monthly|1 month)\b|/month\b|^month$", re.I)
_STIPEND = re.compile(r"\b(?:stipend|unpaid|compensation|salary|earn(?:ings)?)\b", re.I)
_UNPAID = re.compile(
    r"\b(?:unpaid internship|internship is unpaid|stipend:\s*(?:unpaid|none|nil|zero)|no stipend (?:offered|provided|paid))\b",
    re.I,
)
_MISLEADING = re.compile(
    r"\b(?:no (?:actual |real )?internship (?:is )?(?:offered|provided|included)|"
    r"this is (?:only |solely )?a (?:paid )?(?:course|training program(?:me)?)\s*[,;–—-]?\s*(?:and )?not an internship|"
    r"no (?:work|project|tasks) (?:is |are )?required to (?:get|receive) (?:a |the )?certificate)\b",
    re.I,
)
_ACTION = re.compile(
    r"\b(?:build|develop|implement|design|write|test|analy[sz]e|maintain|document|evaluate|"
    r"research|audit|debug|review|clean|prepare|prototype|train|deploy|automate|collect|create)\s+"
    r"(?:(?:a|an|the|new|existing|our|your|real|various)\s+)?[\w-]{2,}(?:\s+[\w-]{2,})?",
    re.I,
)
_DUTIES_HEADER = re.compile(
    r"^(?:key )?(?:responsibilities|duties|what you(?:'ll|’ll| will) do|your role)\s*:?\s*(.*)$",
    re.I,
)
_SECTION_SWITCH = re.compile(
    r"^(?:requirements|eligibility|qualifications|benefits|about|stipend|how to apply)\b",
    re.I,
)
_DUTY_SUBJECT = re.compile(
    r"^(?:you (?:will|must|would)|interns? (?:will|must)|(?:build|develop|implement|design|write|test|"
    r"analy[sz]e|maintain|document|evaluate|research|audit|debug|review|clean|prepare|prototype|deploy|automate|collect|create)\b)",
    re.I,
)
_GENERIC_TASK = re.compile(
    r"^(?:things|stuff|skills|experience|opportunities|impact|various tasks|different tasks)\b",
    re.I,
)
_ELIGIBILITY = re.compile(
    r"\b(?:eligibility|minimum (?:qualifications|experience)|required skills|applicants? must|"
    r"candidates? must|graduat(?:ion|ing)|currently (?:enrolled|pursuing)|\d+\s*(?:years?|months?) of experience|"
    r"no prior experience (?:required|needed)|(?:B\.?Tech|Bachelor(?:'s)? degree).{0,30}(?:preferred|required))\b",
    re.I,
)
_UNKNOWN_EMPLOYERS = {
    "",
    "unknown",
    "confidential",
    "undisclosed",
    "n/a",
    "stealth startup",
    "private employer",
}
_UNDISCLOSED = re.compile(
    r"\b(?:tbd|coming soon|to be announced|will be shared|not disclosed|no details)\b",
    re.I,
)


def excerpts(text: str | None) -> tuple[str, ...]:
    # Final punctuation only separates a sentence at whitespace. Decimal amounts
    # and abbreviations within a word stay intact.
    return tuple(
        value.strip(" \t•")[:500]
        for value in re.split(r"[\n;]+|(?<=[.!?])\s+|,?\s+\bbut\s+", text or "")
        if value.strip(" \t•")
    )


def _amounts(text: str) -> tuple[Decimal, ...]:
    return tuple(
        Decimal(match[1].replace(",", "")) * (100_000 if match[2] else 1)
        for match in _AMOUNT.finditer(text)
    )


def fee_signal(
    lines: tuple[str, ...],
) -> tuple[Result, tuple[str, ...], str, Severity, Strength]:
    mention = ()
    for line in lines:
        if _WARNING_EXAMPLE.search(line) or _NEGATED_FEE.search(line):
            continue
        gift = _GIFT_REQUEST.search(line) and _RECRUITMENT.search(line)
        if not (_FEE.search(line) or gift):
            continue
        if gift or _FEE_ACTION.search(line) or _amounts(line):
            return (
                Result.WARNING,
                (line,),
                "The listing appears to request an applicant fee or deposit. Verify through the employer’s independent hiring channel.",
                Severity.HIGH,
                Strength.STRONG,
            )
        mention = (line,)
    if mention:
        return (
            Result.REVIEW,
            mention,
            "The listing mentions a fee or deposit. The payer and timing are unclear.",
            Severity.MEDIUM,
            Strength.LIMITED,
        )
    return (
        Result.CONFIRMED,
        (),
        "No applicant fee request matched the configured rules in the inspected text.",
        Severity.INFO,
        Strength.LIMITED,
    )


def certificate_sale(lines: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        line
        for line in lines
        if _CERTIFICATE.search(line)
        and _CERTIFICATE_SALE.search(line)
        and not _CERTIFICATE_LEGIT.search(line)
        and not _NEGATED_FEE.search(line)
    )[:2]


def misleading_role(lines: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(line for line in lines if _MISLEADING.search(line))[:2]


def is_internship(listing: TrustInput) -> bool:
    return listing.employment_type == EmploymentType.INTERNSHIP or (
        listing.employment_type == EmploymentType.UNKNOWN
        and re.search(r"\b(?:intern|internship)\b", listing.title, re.I) is not None
    )


def exceptional_pay(
    listing: TrustInput, lines: tuple[str, ...], threshold: int
) -> tuple[tuple[str, ...], bool, tuple[str, ...]]:
    amounts = []
    comparable = []
    for pay in listing.compensation:
        if (pay.currency or "").upper() == "INR" and _MONTHLY.search(
            pay.interval or ""
        ):
            stated = max(
                (value for value in (pay.minimum, pay.maximum) if value is not None),
                default=None,
            )
            if stated is not None:
                excerpt = f"Source states up to INR {stated:,.0f} per month."
                comparable.append(excerpt)
                if stated >= threshold:
                    amounts.append(excerpt)
    combined = tuple(
        dict.fromkeys(
            (
                *lines,
                *(pay.description for pay in listing.compensation if pay.description),
            )
        )
    )
    promotional = False
    for line in combined:
        if _MONTHLY.search(line) and _STIPEND.search(line) and not _FEE.search(line):
            stated = _amounts(line)
            if stated:
                comparable.append(line)
                if max(stated) >= threshold:
                    amounts.append(line)
                    promotional |= bool(_PROMISE.search(line))
    return tuple(amounts[:3]), promotional, tuple(comparable[:3])


def responsibilities(description: str | None) -> tuple[str, ...]:
    section = False
    matches = []
    for raw in (description or "").splitlines():
        line = raw.strip(" \t#-*•")
        if heading := _DUTIES_HEADER.fullmatch(line):
            section = True
            line = heading[1].strip()
        elif _SECTION_SWITCH.match(line):
            section = False
        if (section or _DUTY_SUBJECT.match(line)) and (match := _ACTION.search(line)):
            task = re.sub(
                r"^(?:a|an|the|new|existing|our|your|real)\s+",
                "",
                match[0].partition(" ")[2],
                flags=re.I,
            )
            if not _GENERIC_TASK.match(task):
                matches.append(line[:350])
    return tuple(dict.fromkeys(matches))[:3]


def employer_named(company: str) -> bool:
    return " ".join(company.casefold().split()) not in _UNKNOWN_EMPLOYERS


def stipend(listing: TrustInput, lines: tuple[str, ...]) -> tuple[str, ...]:
    evidence = []
    for item in listing.compensation:
        if item.currency and (item.minimum is not None or item.maximum is not None):
            low, high = item.minimum, item.maximum
            evidence.append(
                f"{item.currency} minimum {low if low is not None else 'unspecified'}, maximum {high if high is not None else 'unspecified'} ({item.interval or 'period unspecified'})."
            )
        elif item.description and (
            _amounts(item.description) or _UNPAID.search(item.description)
        ):
            evidence.append(item.description[:350])
    return (
        tuple(evidence[:2])
        or tuple(
            line
            for line in lines
            if _UNPAID.search(line) or (_STIPEND.search(line) and _amounts(line))
        )[:2]
    )


def eligibility(listing: TrustInput, lines: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            line[:350]
            for line in (*listing.eligibility_requirements, *lines)
            if len(line.strip()) > 10
            and not _UNDISCLOSED.search(line)
            and (line in listing.eligibility_requirements or _ELIGIBILITY.search(line))
        )
    )[:3]
