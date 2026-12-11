"""Deterministic extraction and evaluation of stated eligibility requirements."""

import re
from dataclasses import dataclass
from decimal import Decimal

from nextmove_ai.discovery.classification import employment_type, work_mode
from nextmove_ai.discovery.geography import india_scope
from nextmove_ai.discovery.models import (
    EmploymentType,
    IndiaLocation,
    Location,
    WorkMode,
)

from .models import Candidate, CheckState, EligibilityCheck, EligibilityState, Listing
from .skill_signals import skill_mentions

_REQUIRED = re.compile(
    r"^(?:requirements?|(?:minimum |basic |mandatory |required )?qualifications?|"
    r"required skills|essential skills|eligibility(?: requirements)?|what you(?:'ll|’ll) need)"
    r"(?:\s*:\s*(.*))?\s*$",
    re.I,
)
_OPTIONAL = re.compile(
    r"\b(?:preferred|nice[- ]to[- ]have|ideally|bonus|desirable|good to have|a plus)\b",
    re.I,
)
_OTHER = re.compile(
    r"^(?:responsibilities|about(?: us| the role)?|what you(?:'ll|’ll) do|benefits|"
    r"perks|how to apply|why join us)\b",
    re.I,
)
_EXPLICIT = re.compile(
    r"\b(?:must (?:have|hold|be|currently)|(?:is|are) required|mandatory|"
    r"(?:graduat(?:e|es|ing|ion)|batch|class) (?:of|in|years?)|only (?:apply|eligible))\b",
    re.I,
)
_GRAD = re.compile(
    r"\b(?:graduat(?:e|es|ing|ion)|batch|class of|graduation year)s?\b", re.I
)
_YEAR = r"(?:19\d{2}|20\d{2}|21\d{2}|2200)"
_GRAD_RANGE = re.compile(rf"({_YEAR})\s*(?:[-–—]|to|through)\s*({_YEAR})", re.I)
_EDUCATION = {
    "bachelor's": r"\b(?:bachelor(?:['’]s)?|b\.?tech|b\.?sc|bca|b\.e\.?|undergraduate degree)\b",
    "master's": r"\b(?:master(?:['’]s)?|m\.?tech|m\.?sc|mca|mba|postgraduate degree)\b",
    "doctorate": r"\b(?:ph\.?d|doctorate|doctoral)\b",
    "diploma": r"\bdiploma\b",
}
_DISCIPLINES = {
    "computer science": r"\b(?:computer science|cse|computer engineering)\b",
    "information technology": r"\b(?:information technology|information systems)\b",
    "data science": r"\bdata science\b",
    "electrical engineering": r"\b(?:electronics|electrical engineering|ece|eee)\b",
    "mechanical engineering": r"\bmechanical engineering\b",
    "mathematics": r"\b(?:mathematics|maths)\b",
    "statistics": r"\bstatistics\b",
}
_ENROLLED = re.compile(
    r"\b(?:currently (?:enrolled|pursuing)|enrol(?:l)?ed students?|final[- ]year|penultimate[- ]year|"
    r"(?:current|undergraduate|postgraduate|college|university) students?)\b",
    re.I,
)
_CREDENTIAL = re.compile(r"\b(?:certified|certificat\w*|licen[cs]e)\b", re.I)
_EXEMPT = re.compile(
    r"\bno\b.{0,70}\b(?:degree|certificate|certification)\b.{0,15}\b(?:required|needed)\b"
    r"|\b(?:degree|certificate|certification)\b.{0,15}\b(?:not required|not needed|optional)\b",
    re.I,
)
_OTHER_QUALIFICATION = re.compile(
    r"\b(?:cgpa|gpa|citizens?|citizenship|domicile|security clearance|age limit|portfolio(?: is)? required)\b",
    re.I,
)
_NO_EXPERIENCE = re.compile(
    r"\b(?:no (?:prior |professional |work )?experience (?:is )?(?:required|needed)|first[- ]time applicants welcome)\b",
    re.I,
)
_EXPERIENCE = re.compile(
    r"(?P<first>\d+(?:\.\d+)?)\s*\+?\s*(?:(?:[-–—]|to)\s*(?P<second>\d+(?:\.\d+)?)\s*\+?\s*)?"
    r"(?P<unit>years?|yrs?|months?|mos?)\b",
    re.I,
)
_EXP_CONTEXT = re.compile(r"\bexperience\b", re.I)
_MAXIMUM = re.compile(r"\b(?:up to|at most|maximum(?: of)?|no more than)\s*$", re.I)
_SPONSORSHIP = re.compile(
    r"\b(?:visa (?:or work permit )?sponsorship (?:is )?(?:available|provided|offered)|we (?:can|will) sponsor)\b",
    re.I,
)
_AUTHORIZATION = re.compile(
    r"\b(?:work authori[sz]ation|right to work|authori[sz]ed to work|eligible to work|visa sponsorship|work permits?)\b",
    re.I,
)
_AUTH_COUNTRY_NAMES = {
    "india": "IN",
    "united states": "US",
    "u.s.": "US",
    "usa": "US",
    "united kingdom": "GB",
    "canada": "CA",
    "singapore": "SG",
    "australia": "AU",
    "japan": "JP",
    "germany": "DE",
}
_AUTH_COUNTRY_ALTERNATIVES = "|".join(re.escape(name) for name in _AUTH_COUNTRY_NAMES)
_AUTH_COUNTRY = re.compile(
    r"\b(?:must|need to|required to)\s+(?:be\s+|have the\s+)?"
    r"(?:authori[sz]ed|eligible|right) to work in (?:the )?("
    + _AUTH_COUNTRY_ALTERNATIVES
    + r")(?![\w-])(?:\s+or\s+(?:the )?("
    + _AUTH_COUNTRY_ALTERNATIVES
    + r")(?![\w-]))?",
    re.I,
)
_MONTHLY = re.compile(
    r"(?:\bper[- ]month\b|/month\b|\bmonthly\b|\b1 month\b|^month$)", re.I
)
_INR_AMOUNT = re.compile(
    r"(?:₹|INR\s*|Rs\.?\s*)(\d[\d,]*(?:\.\d+)?)(?:\s*[-–—]\s*(?:₹|INR\s*|Rs\.?\s*)?(\d[\d,]*(?:\.\d+)?))?",
    re.I,
)
_UNPAID = re.compile(
    r"\b(?:this (?:is an|internship is) unpaid|unpaid internship|stipend:\s*unpaid|"
    r"no stipend (?:is )?(?:provided|offered|paid))\b",
    re.I,
)


@dataclass(frozen=True)
class Requirements:
    has_source_text: bool
    lines: tuple[str, ...]
    skills: tuple[str, ...]
    qualifications: tuple[str, ...]
    graduation_lines: tuple[str, ...]
    experience_min: float | None
    experience_max: float | None
    experience_text: str | None


def _key(text: str) -> str:
    return " ".join(text.casefold().split())


def _terms(text: str, patterns: dict[str, str]) -> set[str]:
    return {key for key, pattern in patterns.items() if re.search(pattern, text, re.I)}


def _explicit_requirement_lines(listing: Listing) -> tuple[str, ...]:
    lines = [
        line.strip()
        for line in listing.eligibility_requirements
        if line.strip() and not _OPTIONAL.search(line)
    ]
    required_section = False
    experience_section = False
    for source_line in (listing.description or "").splitlines():
        line = source_line.strip(" \t#-*•")
        if heading := re.fullmatch(r"experience(?:\s*:\s*(.*))?", line, re.I):
            required_section = False
            experience_section = True
            if heading[1]:
                lines.append(f"Experience: {heading[1]}")
            continue
        if not line or _OPTIONAL.search(line):
            if line.rstrip(":").casefold() in {
                "preferred",
                "preferred qualifications",
                "nice to have",
                "good to have",
                "bonus",
            }:
                required_section = False
                experience_section = False
            continue
        if _OTHER.match(line) or (line.endswith(":") and not _REQUIRED.fullmatch(line)):
            required_section = False
            experience_section = False
            continue
        if heading := _REQUIRED.fullmatch(line):
            required_section = True
            experience_section = False
            if value := (heading[1] or "").strip():
                lines.append(value)
        elif experience_section and _EXPERIENCE.match(line):
            lines.append(f"Experience: {line}")
        elif required_section or _EXPLICIT.search(line):
            lines.append(line)
    return tuple(dict.fromkeys(lines))


def _experience(
    listing: Listing, lines: tuple[str, ...]
) -> tuple[float | None, float | None, str | None]:
    evidence = []
    for line in lines:
        if not _EXP_CONTEXT.search(line) or _NO_EXPERIENCE.search(line):
            continue
        if (match := _EXPERIENCE.search(line)) and not _GRAD.search(line):
            evidence.append((line, match))
    if (
        not evidence
        and listing.required_experience
        and (match := _EXPERIENCE.search(listing.required_experience))
    ):
        evidence.append((listing.required_experience, match))
    if not evidence and _NO_EXPERIENCE.search(listing.description or ""):
        return 0, None, _NO_EXPERIENCE.search(listing.description or "")[0]

    lower = []
    upper = []
    for text, match in evidence:
        amount = float(match["first"]) / (
            12 if match["unit"].lower().startswith("mo") else 1
        )
        if _MAXIMUM.search(text[: match.start()]):
            upper.append(amount)
        else:
            lower.append(amount)
    return (
        max(lower, default=None),
        min(upper, default=None),
        " / ".join(text for text, _ in evidence) or listing.required_experience,
    )


def extract_requirements(listing: Listing) -> Requirements:
    lines = _explicit_requirement_lines(listing)
    all_lines = tuple(
        dict.fromkeys((*lines, *(listing.description or "").splitlines()))
    )
    graduation = tuple(
        line
        for line in all_lines
        if not _OPTIONAL.search(line)
        and _GRAD.search(line)
        and (
            re.search(_YEAR, line)
            or re.search(r"\b(?:graduates only|batch of|graduation year)\b", line, re.I)
        )
        and not re.search(r"\b(?:founded|since|established)\b", line, re.I)
    )
    qualifications = tuple(
        line
        for line in lines
        if (
            _terms(line, _EDUCATION)
            or _ENROLLED.search(line)
            or _CREDENTIAL.search(line)
            or _OTHER_QUALIFICATION.search(line)
        )
        and not _AUTHORIZATION.search(line)
        and not _EXEMPT.search(line)
    )
    minimum, maximum, evidence = _experience(listing, lines)
    return Requirements(
        bool((listing.description or "").strip() or listing.eligibility_requirements),
        lines,
        tuple(
            sorted(
                {
                    mention.skill
                    for mention in skill_mentions(
                        listing.description or "", listing.eligibility_requirements
                    )
                    if mention.signal == "required"
                }
            )
        ),
        qualifications,
        graduation,
        minimum,
        maximum,
        evidence,
    )


def _check(name: str, state: CheckState, message: str) -> EligibilityCheck:
    return EligibilityCheck(constraint=name, state=state, explanation=message)


def _is_india_preference(value: str) -> bool:
    return value in set(IndiaLocation) or bool(
        india_scope((Location(name=value),), WorkMode.ON_SITE, None)[0]
    )


def _preferred_locations(candidate: Candidate) -> set[str]:
    return {
        str(IndiaLocation.REMOTE_INDIA)
        if _key(value) in {"remote india", "india remote"}
        else _key(value)
        for value in candidate.preferences.locations
    }


def _location_check(candidate: Candidate, listing: Listing) -> EligibilityCheck:
    name = "location preferences"
    desired = _preferred_locations(candidate)
    modes = {work_mode(value, ()) for value in candidate.preferences.work_modes}
    if not desired and not modes:
        return _check(
            name,
            CheckState.NOT_APPLICABLE,
            "The candidate has no location or work-mode restriction.",
        )
    if (
        modes
        and listing.work_mode != WorkMode.UNKNOWN
        and listing.work_mode not in modes
    ):
        if WorkMode.UNKNOWN in modes:
            return _check(
                name,
                CheckState.UNKNOWN,
                "A candidate work-mode preference could not be normalized.",
            )
        return _check(
            name, CheckState.UNMET, f"Listing work mode is {listing.work_mode}."
        )
    anchored = {
        _key(value)
        for value in (listing.location, *(item.name for item in listing.locations))
        if value
    }
    advertised = anchored | {
        part.strip()
        for label in anchored
        for part in re.split(r"[,;|/]|\s+-\s+", label)
    }
    reported = {str(loc) for loc in listing.india_locations}
    matches = bool(desired & (advertised | reported))
    for value in desired:
        regions, _ = india_scope((Location(name=value),), WorkMode.ON_SITE, None)
        matches |= any(
            region != IndiaLocation.OTHER_INDIA and region in reported
            for region in regions
        )
    if desired and not matches:
        if (
            not advertised
            and not reported
            or listing.work_mode == WorkMode.REMOTE
            and not remote_scoped(listing)
        ):
            return _check(
                name,
                CheckState.UNKNOWN,
                "The source gives no comparable location or remote eligibility.",
            )
        return _check(
            name,
            CheckState.UNMET,
            "The advertised location is outside the candidate's selected locations.",
        )
    if modes and listing.work_mode == WorkMode.UNKNOWN:
        return _check(
            name,
            CheckState.UNKNOWN,
            "The listing does not state a compatible work mode.",
        )
    return _check(
        name,
        CheckState.MET,
        "The advertised location and work mode match the stated restrictions.",
    )


def remote_scoped(listing: Listing) -> bool:
    if IndiaLocation.REMOTE_INDIA in listing.india_locations:
        return True
    return any(
        _key(item.name) not in {"remote", "fully remote", "anywhere", "worldwide"}
        and item.country is not None
        and item.country.upper() not in {"IN", "INDIA"}
        for item in listing.locations
    )


def _countries(
    candidate: Candidate, listing: Listing
) -> tuple[EligibilityCheck, EligibilityCheck]:
    countries = set()
    if listing.india_locations:
        countries.add("IN")
    if listing.work_mode != WorkMode.REMOTE or remote_scoped(listing):
        for value in (listing.country, *(item.country for item in listing.locations)):
            if value and re.fullmatch(r"[A-Za-z]{2}", value):
                countries.add(value.upper())
    explicit_countries = {
        _AUTH_COUNTRY_NAMES[name.casefold()]
        for match in _AUTH_COUNTRY.finditer(listing.description or "")
        for name in match.groups()
        if name
    }
    if explicit_countries:
        if countries and not countries & explicit_countries:
            return (
                _check(
                    "country",
                    CheckState.UNKNOWN,
                    "The advertised location and stated work-authorization countries conflict.",
                ),
                _check(
                    "work authorization",
                    CheckState.UNKNOWN,
                    "The listing needs review before comparing authorization.",
                ),
            )
        countries = countries & explicit_countries if countries else explicit_countries
    desired = set(candidate.preferences.countries)
    locations = _preferred_locations(candidate)
    if locations and all(_is_india_preference(value) for value in locations):
        desired = desired & {"IN"} if desired else {"IN"}
        if not desired:
            return (
                _check(
                    "country",
                    CheckState.UNMET,
                    "The candidate's country and location restrictions conflict.",
                ),
                _check(
                    "work authorization",
                    CheckState.NOT_APPLICABLE,
                    "No country is viable under the candidate's restrictions.",
                ),
            )
    if not countries:
        return (
            _check(
                "country",
                CheckState.UNKNOWN,
                "The listing does not identify a confirmed work country.",
            ),
            _check(
                "work authorization",
                CheckState.UNKNOWN,
                "Work authorization cannot be compared without a work country.",
            ),
        )
    viable = countries & desired if desired else countries
    if not viable:
        return (
            _check(
                "country",
                CheckState.UNMET,
                f"Advertised country scope {', '.join(sorted(countries))} is outside the candidate's preferences.",
            ),
            _check(
                "work authorization",
                CheckState.NOT_APPLICABLE,
                "No advertised work country matches the country preference.",
            ),
        )
    country = _check(
        "country",
        CheckState.MET,
        f"Comparable country scope: {', '.join(sorted(viable))}.",
    )
    auth = candidate.work_authorized_countries
    if auth is None:
        state = CheckState.UNKNOWN
        detail = "The candidate has not declared countries where they are authorized to work."
    elif viable.intersection(auth):
        state = CheckState.MET
        detail = (
            "The candidate declares work authorization in a viable advertised country."
        )
    elif _SPONSORSHIP.search(listing.description or ""):
        state = CheckState.UNKNOWN
        detail = "The candidate lacks matching declared authorization and the employer advertises sponsorship."
    else:
        state = CheckState.UNMET
        detail = "The candidate's declared authorization does not cover a viable advertised country."
    return country, _check("work authorization", state, detail)


def _graduation(candidate: Candidate, requirements: Requirements) -> EligibilityCheck:
    name = "graduation year"
    if not requirements.has_source_text:
        return _check(
            name,
            CheckState.UNKNOWN,
            "The listing has no text from which to establish graduation rules.",
        )
    if not requirements.graduation_lines:
        return _check(
            name,
            CheckState.NOT_APPLICABLE,
            "No explicit graduation-year rule was found.",
        )
    groups = []
    for line in requirements.graduation_lines:
        years = {int(value) for value in re.findall(_YEAR, line)}
        if re.search(
            r"\b(?:before|after|since|earlier|later|onward|at least)\b", line, re.I
        ):
            years.clear()
        if span := _GRAD_RANGE.search(line):
            start, end = map(int, span.groups())
            years = set(range(start, end + 1)) if 0 <= end - start <= 10 else set()
        groups.append(years)
    selected = {
        year
        for item in candidate.education
        if (year := item.graduation_year) is not None
    }
    known_groups = [group for group in groups if group]
    if (
        not selected
        or len(known_groups) != len(groups)
        or any(group != groups[0] for group in groups)
    ):
        return _check(
            name,
            CheckState.UNKNOWN,
            f"Graduation rule or candidate year needs review: {' / '.join(requirements.graduation_lines)}",
        )
    if (
        selected & groups[0]
        and any(
            item.graduation_year not in groups[0] and item.degree is not None
            for item in candidate.education
        )
        and any(_terms(line, _EDUCATION) for line in requirements.graduation_lines)
    ):
        return _check(
            name,
            CheckState.UNKNOWN,
            "The employer's graduation rule may apply to a specific degree.",
        )
    matched = bool(selected & groups[0])
    return _check(
        name,
        CheckState.MET if matched else CheckState.UNMET,
        f"Employer specifies {', '.join(map(str, sorted(groups[0])))}. Candidate declares {', '.join(map(str, sorted(selected)))}.",
    )


def _qualification_state(candidate: Candidate, line: str) -> CheckState:
    degrees = _terms(line, _EDUCATION)
    fields = _terms(line, _DISCIPLINES)
    enrolled = bool(_ENROLLED.search(line))
    credential = bool(_CREDENTIAL.search(line))
    other = bool(_OTHER_QUALIFICATION.search(line)) or bool(
        re.search(r"\b(?:final|penultimate)[- ]year\b", line, re.I)
    )
    if credential:
        if not any(
            _CREDENTIAL.search(certificate) and _key(certificate) in _key(line)
            for certificate in candidate.reviewed_certifications
        ):
            return CheckState.UNKNOWN
    if other:
        return CheckState.UNKNOWN
    if not (degrees or enrolled):
        return CheckState.MET if credential else CheckState.UNKNOWN
    if (len(degrees) > 1 or len(fields) > 1) and not re.search(r"\bor\b|/", line, re.I):
        return CheckState.UNKNOWN
    states = []
    for item in candidate.education:
        actual_degrees = _terms(item.degree or "", _EDUCATION)
        actual_fields = _terms(item.discipline or "", _DISCIPLINES)
        if degrees and actual_degrees and not degrees & actual_degrees:
            states.append(CheckState.UNMET)
        elif fields and actual_fields and not fields & actual_fields:
            states.append(CheckState.UNMET)
        elif (
            degrees
            and not actual_degrees
            or fields
            and not actual_fields
            or item.completed is None
        ):
            states.append(CheckState.UNKNOWN)
        elif item.completed == enrolled:
            states.append(CheckState.UNMET)
        else:
            states.append(CheckState.MET)
    if CheckState.MET in states:
        return CheckState.MET
    if (
        not states
        or CheckState.UNKNOWN in states
        or re.search(r"\b(?:equivalent|related (?:field|degree))\b", line, re.I)
    ):
        return CheckState.UNKNOWN
    return CheckState.UNMET


def _qualifications(
    candidate: Candidate, requirements: Requirements
) -> tuple[EligibilityCheck, ...]:
    name = "mandatory qualifications"
    if not requirements.has_source_text:
        return (
            _check(
                name,
                CheckState.UNKNOWN,
                "The listing has no text from which to establish formal qualifications.",
            ),
        )
    if not requirements.qualifications:
        return (
            _check(
                name,
                CheckState.NOT_APPLICABLE,
                "No explicit academic, credential, or other hard qualification was detected.",
            ),
        )
    return tuple(
        _check(
            name, _qualification_state(candidate, line), f"Employer requirement: {line}"
        )
        for line in requirements.qualifications
    )


def _experience_check(candidate: Candidate, req: Requirements) -> EligibilityCheck:
    name = "required experience"
    minimum, maximum = req.experience_min, req.experience_max
    actual = candidate.professional_experience_years
    if minimum is None and maximum is None:
        return _check(
            name,
            CheckState.UNKNOWN,
            f"No comparable numeric experience rule. {req.experience_text or ''}".strip(),
        )
    if minimum is not None and maximum is not None and minimum > maximum:
        return _check(
            name,
            CheckState.UNKNOWN,
            "The extracted minimum and maximum experience conflict.",
        )
    if minimum == 0 and maximum is None:
        return _check(
            name, CheckState.MET, f"Source accepts zero years. {req.experience_text}"
        )
    if actual is None:
        return _check(
            name,
            CheckState.UNKNOWN,
            f"Candidate experience is undeclared. {req.experience_text}",
        )
    outside = (minimum is not None and actual < minimum) or (
        maximum is not None and actual > maximum
    )
    return _check(
        name,
        CheckState.UNMET if outside else CheckState.MET,
        f"Candidate declares {actual:g} years. Employer evidence: {req.experience_text}",
    )


def _employment(candidate: Candidate, listing: Listing) -> EligibilityCheck:
    name = "employment type"
    requested = candidate.preferences.employment_types
    if not requested:
        return _check(
            name,
            CheckState.NOT_APPLICABLE,
            "The candidate has no employment-type restriction.",
        )
    normalized = {employment_type(value, "") for value in requested}
    if listing.employment_type == EmploymentType.UNKNOWN:
        return _check(
            name,
            CheckState.UNKNOWN,
            "The source does not identify the employment type.",
        )
    if listing.employment_type in normalized:
        return _check(
            name, CheckState.MET, f"The listing is {listing.employment_type}."
        )
    if EmploymentType.UNKNOWN in normalized:
        return _check(
            name,
            CheckState.UNKNOWN,
            "A candidate employment-type preference could not be normalized.",
        )
    return _check(
        name,
        CheckState.UNMET,
        f"The listing is {listing.employment_type}, outside the requested types.",
    )


def _stipend(candidate: Candidate, listing: Listing) -> EligibilityCheck:
    name = "stipend"
    threshold = candidate.preferences.minimum_monthly_stipend_inr
    if threshold is None or listing.employment_type not in {
        EmploymentType.INTERNSHIP,
        EmploymentType.UNKNOWN,
    }:
        return _check(
            name,
            CheckState.NOT_APPLICABLE,
            "There is no applicable internship stipend restriction.",
        )
    amounts = []
    for pay in listing.compensation:
        if (
            (pay.currency or "").upper() == "INR"
            and _MONTHLY.search(pay.interval or "")
            and (pay.minimum is not None or pay.maximum is not None)
        ):
            amounts.append((pay.minimum, pay.maximum))
        elif (
            pay.description
            and _MONTHLY.search(pay.description)
            and (match := _INR_AMOUNT.search(pay.description))
        ):
            first = Decimal(match[1].replace(",", ""))
            second = Decimal(match[2].replace(",", "")) if match[2] else first
            if re.search(
                r"\b(?:up to|maximum)\b", pay.description[: match.start()], re.I
            ):
                amounts.append((None, first))
            elif re.search(
                r"\b(?:from|starting at|at least|minimum)\b",
                pay.description[: match.start()],
                re.I,
            ):
                amounts.append((first, None))
            else:
                amounts.append((first, second))
        else:
            amounts.append((None, None))
    if _UNPAID.search(listing.description or ""):
        amounts.append((Decimal(0), Decimal(0)))
    reason = f"Candidate minimum is INR {threshold:,} per month."
    valid = bool(amounts) and all(
        low is None or high is None or low <= high for low, high in amounts
    )
    if valid and all(high is not None and high < threshold for _, high in amounts):
        return _check(
            name,
            CheckState.UNMET,
            f"{reason} All disclosed monthly INR maxima fall below it.",
        )
    if valid and all(low is not None and low >= threshold for low, _ in amounts):
        return _check(
            name, CheckState.MET, f"{reason} All disclosed monthly INR minima meet it."
        )
    return _check(
        name,
        CheckState.UNKNOWN,
        f"{reason} The source pay is missing, non-comparable, or crosses that threshold.",
    )


def check_eligibility(
    candidate: Candidate,
    listing: Listing,
    requirements: Requirements,
) -> tuple[EligibilityState, tuple[EligibilityCheck, ...]]:
    checks = (
        *_countries(candidate, listing),
        _graduation(candidate, requirements),
        *_qualifications(candidate, requirements),
        _employment(candidate, listing),
        _experience_check(candidate, requirements),
        _location_check(candidate, listing),
        _stipend(candidate, listing),
    )
    states = {check.state for check in checks}
    if CheckState.UNMET in states:
        return EligibilityState.INELIGIBLE, checks
    if CheckState.UNKNOWN in states:
        return EligibilityState.UNKNOWN, checks
    return EligibilityState.ELIGIBLE, checks
