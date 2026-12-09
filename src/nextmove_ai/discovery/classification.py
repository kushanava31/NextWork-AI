"""Evidence-based employment, seniority, and eligibility rules."""

import re
from dataclasses import dataclass

from .models import CareerStage, EmploymentType, WorkMode

_INTERNSHIP_TITLE = re.compile(r"\b(?:interns?|internships?)\b", re.IGNORECASE)
_INTERNSHIP_SUPPORT_TITLE = re.compile(
    r"\binternship (?:program(?:me)? )?(?:manager|coordinator|lead|director|recruiter)\b",
    re.IGNORECASE,
)
_FRESHER = re.compile(
    r"\b(?:freshers?|new grads?|new graduates?|recent graduates?|graduate (?:engineer )?trainees?"
    r"|graduate programs?|graduate programmes?|campus hir(?:e|ing)"
    r"|no (?:prior |professional |work )?experience (?:is )?(?:needed|required))\b",
    re.IGNORECASE,
)
_EARLY_TITLE = re.compile(
    r"\b(?:junior|entry[- ]level|trainee|apprentice|software (?:development )?(?:developer|engineer) [i1]"
    r"|(?:sde|swe)[ -]?1)\b",
    re.IGNORECASE,
)
_SENIOR_TITLE = re.compile(
    r"\b(?:senior|sr\.?|staff|principal|director|head of|lead|manager|chief|vice president"
    r"|(?:sde|swe)[ -]?[3-9]"
    r"|software (?:development )?(?:engineer|developer) (?:iii|iv|v|[3-9]))\b",
    re.IGNORECASE,
)
_YEARS = (
    r"(?<![\d.])(?P<minimum>\d{1,2}(?:\.\d+)?)(?:\+)?"
    r"(?:\s*(?:[-–—]|to)\s*\d{1,2}(?:\.\d+)?\+?)?\s*(?:years?|yrs?)\b"
)
_EXPERIENCE = re.compile(
    rf"(?P<years>{_YEARS})\s+(?:[a-z][a-z/-]*\s+){{0,6}}?experience\b",
    re.IGNORECASE,
)
_EXPERIENCE_LABEL = re.compile(
    rf"^\W*(?:(?:required|minimum|relevant|professional|work)\s+)?experience"
    rf"\s*[:–—-]\s*(?:at least\s+)?(?P<years>{_YEARS})",
    re.IGNORECASE,
)
_REQUIREMENT_PREFIX = re.compile(
    r"^\W*(?:[-*•]\s*)?(?:at least\s+|minimum(?: of)?\s+|you (?:have|bring|must have)\s+"
    r"|with\s+)?$",
    re.IGNORECASE,
)
_OPTIONAL = re.compile(
    r"\b(?:preferred|preferably|nice to have|nice-to-have|bonus|would be a plus|desirable)\b",
    re.IGNORECASE,
)
_FRESHER_EXCLUSIONS = re.compile(
    r"\b(?:not eligible|not considered|not accepted|need not apply|no freshers?|"
    r"not (?:open|available) to (?:freshers?|new graduates?))\b",
    re.IGNORECASE,
)
_EDUCATION = re.compile(
    r"^\W*(?:must (?:have|hold|be)|currently (?:enrolled|pursuing)|"
    r"(?:bachelor|master|doctoral)(?:['’]s)? degree|(?:b\.?tech|m\.?tech|ph\.?d)\b)",
    re.IGNORECASE,
)
_REQUIREMENTS_HEADERS = {
    "eligibility",
    "requirements",
    "qualifications",
    "minimum qualifications",
    "basic qualifications",
    "required qualifications",
    "what you'll need",
    "what you’ll need",
    "what you bring",
    "what we're looking for",
    "what we’re looking for",
}
_OTHER_HEADERS = {
    "nice to have",
    "preferred qualifications",
    "preferred skills",
    "bonus points",
    "benefits",
    "responsibilities",
    "key responsibilities",
    "what you'll do",
    "what you’ll do",
    "about us",
    "about the role",
    "why join us",
    "equal opportunity",
    "about you",
}


@dataclass(frozen=True)
class Classification:
    stage: CareerStage
    fresher_eligible: bool | None
    required_experience: str | None
    requirements: tuple[str, ...]
    evidence: tuple[str, ...]


def _key(value: str | None) -> str:
    return re.sub(r"[^a-z]", "", (value or "").casefold())


def employment_type(raw: str | None, title: str) -> EmploymentType:
    compact = _key(raw)
    if compact.startswith(("intern", "summerintern")):
        return EmploymentType.INTERNSHIP
    if compact.startswith("apprentice"):
        return EmploymentType.APPRENTICESHIP
    if _INTERNSHIP_TITLE.search(title) and not _INTERNSHIP_SUPPORT_TITLE.search(title):
        return EmploymentType.INTERNSHIP
    if compact.startswith(("contingent", "contract", "fixedterm", "freelance")):
        return EmploymentType.CONTRACT
    if compact.startswith(("temporary", "temp")):
        return EmploymentType.TEMPORARY
    if compact.endswith("parttime"):
        return EmploymentType.PART_TIME
    if compact.endswith("fulltime"):
        return EmploymentType.FULL_TIME
    if re.search(r"\bapprentice\b", title, re.IGNORECASE):
        return EmploymentType.APPRENTICESHIP
    return EmploymentType.UNKNOWN


def work_mode(raw: str | None, locations: tuple[str, ...]) -> WorkMode:
    compact = _key(raw)
    if compact in {"onsite", "inoffice", "office"}:
        return WorkMode.ON_SITE
    if compact in {"hybrid", "remote", "fullyremote"}:
        return WorkMode.HYBRID if compact == "hybrid" else WorkMode.REMOTE

    combined = " ".join(locations)
    if re.search(r"\bhybrid\b", combined, re.IGNORECASE):
        return WorkMode.HYBRID
    if re.search(r"\bremote\b", combined, re.IGNORECASE):
        return WorkMode.REMOTE
    if re.search(r"\bon[- ]?site\b", combined, re.IGNORECASE):
        return WorkMode.ON_SITE
    return WorkMode.UNKNOWN


def classify(
    title: str,
    employment: EmploymentType,
    description: str | None,
    source_requirements: tuple[str, ...],
) -> Classification:
    requirements = list(source_requirements)
    years: list[tuple[float, str]] = []
    fresher_statement: str | None = None
    fresher_excluded = False
    in_requirements = False
    for raw_line in (description or "").splitlines():
        line = " ".join(raw_line.split())
        heading = line.strip(" :*#").casefold()
        if heading in _REQUIREMENTS_HEADERS:
            in_requirements = True
            continue
        if heading in _OTHER_HEADERS or not line:
            in_requirements = False
            continue
        if _OPTIONAL.search(line):
            continue

        label, _, value = line.partition(":")
        inline_requirement = label.casefold() in _REQUIREMENTS_HEADERS and bool(
            value.strip()
        )
        explicitly_required = (
            in_requirements or inline_requirement or line in source_requirements
        )
        experience = _EXPERIENCE_LABEL.search(line) or _EXPERIENCE.search(line)
        if experience and (
            explicitly_required
            or _REQUIREMENT_PREFIX.fullmatch(line[: experience.start()])
        ):
            years.append((float(experience["minimum"]), experience["years"]))
            requirements.append(line)
        if _EDUCATION.search(line) or explicitly_required:
            requirements.append(line)
        if _FRESHER_EXCLUSIONS.search(line):
            fresher_excluded = True
        if (
            _FRESHER.search(line)
            and (
                explicitly_required
                or re.search(
                    r"\b(?:welcome|eligible|encouraged|apply|required)\b",
                    line,
                    re.IGNORECASE,
                )
            )
            and not _FRESHER_EXCLUSIONS.search(line)
        ):
            fresher_statement = line

    required = tuple(dict.fromkeys(requirements))[:15]
    minimum, experience_text = max(
        years, key=lambda item: item[0], default=(None, None)
    )
    if employment == EmploymentType.INTERNSHIP:
        return Classification(
            CareerStage.INTERNSHIP,
            None,
            experience_text,
            required,
            ("Source employment type or title identifies an internship",),
        )

    if minimum is not None and minimum > 2 or _SENIOR_TITLE.search(title):
        evidence = (
            (f"Required experience: {experience_text}",)
            if minimum is not None and minimum > 2
            else (f"Experienced title: {title}",)
        )
        return Classification(
            CareerStage.EXPERIENCED, False, experience_text, required, evidence
        )

    if minimum is not None:
        return Classification(
            CareerStage.ENTRY_LEVEL,
            minimum == 0 and not fresher_excluded,
            experience_text,
            required,
            (f"Required experience: {experience_text}",),
        )
    if not fresher_excluded and (_FRESHER.search(title) or fresher_statement):
        return Classification(
            CareerStage.ENTRY_LEVEL,
            True,
            experience_text,
            required,
            (fresher_statement or f"Fresher title: {title}",),
        )
    if _EARLY_TITLE.search(title) or employment == EmploymentType.APPRENTICESHIP:
        return Classification(
            CareerStage.ENTRY_LEVEL,
            False if fresher_excluded else None,
            experience_text,
            required,
            (f"Early-career title or employment type: {title}",),
        )
    return Classification(
        CareerStage.UNKNOWN,
        False if fresher_excluded else None,
        experience_text,
        required,
        (),
    )
