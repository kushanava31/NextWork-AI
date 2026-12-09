"""Conservative role cohorts and source-backed demand counts."""

import re
from collections import Counter, defaultdict
from itertools import combinations

from sqlalchemy import Engine

from nextmove_ai.profile.vocabulary import find_skills
from nextmove_ai.recommendations.eligibility import extract_requirements
from nextmove_ai.recommendations.models import Listing

from .models import (
    Citation,
    Combination,
    Coverage,
    Demand,
    ExperienceBand,
    Filters,
    MarketReport,
)
from .retrieval import catalogue

_ROLE_FAMILIES = {
    "software engineer": r"\b(?:software (?:development )?(?:engineer|developer)|backend engineer|frontend engineer|full[- ]stack engineer)\b",
    "backend engineer": r"\b(?:back[- ]?end (?:software )?(?:engineer|developer)|(?:engineer|developer) [^,\n]{0,18},?\s*(?:model )?api(?: platform)?)\b",
    "frontend engineer": r"\b(?:front[- ]?end (?:software )?(?:engineer|developer)|(?:engineer|developer) [^,\n]{0,18},?\s*front[- ]?end)\b",
    "data scientist": r"\bdata scientist\b",
    "ml engineer": r"\b(?:machine learning (?:operations )?engineer|ml engineer|ai engineer|inference engineer)\b",
    "devops engineer": r"\b(?:devops|site reliability|deployment engineer|platform engineer)\b",
}
_ROLE_ALIASES = {
    "software developer": "software engineer",
    "software engineering": "software engineer",
    "backend developer": "backend engineer",
    "frontend developer": "frontend engineer",
    "machine learning engineer": "ml engineer",
}
_OPTIONAL_HEAD = re.compile(
    r"^(?:preferred (?:skills|qualifications|experience)|nice[- ]to[- ]haves?|"
    r"good to have|bonus points|desirable (?:skills|experience))"
    r"(?:\s*\(not required\))?(?:\s*:\s*(.*))?$",
    re.I,
)
_REQUIRED_HEAD = re.compile(
    r"^(?:must[- ]have skills|hard requirements|what we(?:'re|’re| are) looking for|"
    r"requirements?|(?:basic |minimum |required )?qualifications?|required skills|eligibility|experience)"
    r"(?:\s*:\s*(.*))?$",
    re.I,
)
_OPTIONAL_CUE = re.compile(
    r"\b(?:preferred|desirable|would be a plus|a nice[- ]to[- ]have|bonus if)\b", re.I
)
_SECTION = re.compile(
    r"^(?:responsibilities|benefits|about|what you|why (?:join|work|sarvam)|how to apply|the role|scope)\b",
    re.I,
)
_NEGATED = re.compile(
    r"\b(?:not required|not needed|not necessary|no experience in)\b", re.I
)
_MIN_YEARS = re.compile(
    r"^(?:at least |minimum(?: of)? )?(\d+(?:\.\d+)?)(?:\+|\s*[-–—]\s*\d+(?:\.\d+)?)?\s+(years?|months?)\b",
    re.I,
)
_TITLE_TOKEN = re.compile(r"[a-z0-9]+")
_REJECT_TITLE = {"senior", "lead", "staff", "principal", "manager", "director"}


def role_sample(
    engine: Engine,
    role: str,
    *,
    filters: Filters | None = None,
    limit: int = 60,
    early_career_only: bool = False,
) -> tuple[list[dict], str]:
    normalized = " ".join(role.casefold().split())
    if len(normalized) < 2 or len(normalized) > 100 or not 1 <= limit <= 250:
        raise ValueError("Use a role of 2–100 characters and a sample limit of 1–250.")
    family = _ROLE_ALIASES.get(normalized, normalized)
    tokens = set(_TITLE_TOKEN.findall(family))
    if not tokens:
        raise ValueError("The role must include a title word.")
    pattern = _ROLE_FAMILIES.get(family)
    matched = []
    for row in catalogue(engine, filters or Filters()):
        title = row["title"].casefold()
        observed = set(_TITLE_TOKEN.findall(title))
        if not (re.search(pattern, title) if pattern else tokens <= observed):
            continue
        if early_career_only and (
            observed & _REJECT_TITLE
            or row["career_stage"] not in {"internship", "entry-level"}
        ):
            continue
        if (row["description"] or "").strip():
            matched.append(row)
    matched.sort(key=lambda row: (row["last_seen_at"], row["id"]), reverse=True)
    rule = (
        f"Titles matching the {family!r} role family."
        if pattern
        else "Titles containing all target-role words."
    )
    if early_career_only:
        rule += " Early-career classifications only."
    return matched[:limit], rule


def _citation(row: dict, excerpt: str) -> Citation:
    source = row["sources"][0]
    return Citation(
        opportunity_id=row["id"],
        title=row["title"],
        company=row["company"],
        source_url=row["source_url"],
        provider=source["provider"],
        board=source["board"],
        observed_at=source["last_seen_at"],
        excerpt=excerpt[:400],
    )


def _section_requirements(
    description: str,
) -> tuple[list[str], dict[str, str], list[float]]:
    section = None
    mandatory, optional, years = [], {}, []
    for raw in description.splitlines():
        line = raw.strip(" \t#*•-")
        if heading := _OPTIONAL_HEAD.fullmatch(line):
            section = "optional"
            line = (heading[1] or "").strip()
        elif heading := _REQUIRED_HEAD.fullmatch(line):
            section = "required"
            line = (heading[1] or "").strip()
        elif _SECTION.match(line) or line.endswith(":"):
            section = None
        if not line:
            continue
        if section == "optional" or _OPTIONAL_CUE.search(line):
            for skill in find_skills(line):
                optional.setdefault(skill, line)
        elif section == "required" and not _NEGATED.search(line):
            mandatory.append(line)
            if match := _MIN_YEARS.match(line):
                minimum = float(match[1]) / (
                    12 if match[2].casefold().startswith("month") else 1
                )
                if minimum <= 40:
                    years.append(minimum)
    return mandatory, optional, years


def _demand(items: dict[str, list[Citation]], size: int) -> tuple[Demand, ...]:
    return tuple(
        Demand(
            skill=skill,
            postings=len(citations),
            share=len(citations) / size,
            evidence=tuple(citations[:3]),
        )
        for skill, citations in sorted(
            items.items(), key=lambda item: (-len(item[1]), item[0])
        )
    )


def market_report(
    engine: Engine,
    role: str,
    *,
    filters: Filters | None = None,
    limit: int = 60,
    min_sample: int = 10,
    early_career_only: bool = False,
) -> MarketReport:
    if min_sample < 1 or min_sample > limit:
        raise ValueError("The minimum sample must be between one and the sample limit.")
    rows, rule = role_sample(
        engine, role, filters=filters, limit=limit, early_career_only=early_career_only
    )
    required, preferred = defaultdict(list), defaultdict(list)
    technologies: Counter = Counter()
    experience: Counter = Counter()
    unknown = 0
    coverage: Counter = Counter()
    citations = []
    for row in rows:
        listing = Listing.model_validate(row)
        req = extract_requirements(listing)
        sources = {
            (item["provider"], item["board"])
            for item in row["sources"]
            if item["available"]
        }
        coverage.update(sources)
        citations.append(_citation(row, listing.description or ""))
        additional, optional, numeric = _section_requirements(listing.description or "")
        confirmed_required = set()
        for line in dict.fromkeys((*req.lines, *additional)):
            if _OPTIONAL_CUE.search(line) or _NEGATED.search(line):
                continue
            for skill in find_skills(line):
                if skill not in confirmed_required:
                    confirmed_required.add(skill)
                    required[skill].append(_citation(row, line))
        for skill, line in optional.items():
            if skill not in confirmed_required:
                preferred[skill].append(_citation(row, line))
        technologies.update(combinations(sorted(confirmed_required), 2))
        if req.experience_min is not None:
            numeric.append(req.experience_min)
        if numeric:
            experience[max(numeric)] += 1
        else:
            unknown += 1

    size = len(rows)
    observations = [citation.observed_at for citation in citations]
    publication = [row["published_at"] for row in rows if row["published_at"]]
    limits = [
        "This is an observed sample from the selected ATS boards, and coverage is incomplete for the Indian job market.",
        "Skill counts use the shared vocabulary and explicit wording. Alternatives count as mentions, and pairs are co-mentions rather than joint obligations.",
        "Employer repetition and recent board snapshots can concentrate the sample. Results describe postings, not hiring outcomes.",
    ]
    if size < min_sample:
        limits.append(
            f"Only {size} relevant postings met the scope. The configured summary minimum is {min_sample}; treat counts as exploratory."
        )
    if size and len({provider for provider, _ in coverage}) < 2:
        limits.append("The sample draws from a single ATS provider.")
    return MarketReport(
        role=role.strip(),
        cohort_rule=rule,
        sample_size=size,
        target_sample_size=min_sample,
        sufficient_for_summary=size >= min_sample,
        coverage=tuple(
            Coverage(provider=provider, board=board, postings=count)
            for (provider, board), count in sorted(coverage.items())
        ),
        observed_from=min(observations, default=None),
        observed_to=max(observations, default=None),
        earliest_publication=min(publication, default=None),
        latest_publication=max(publication, default=None),
        publication_dates_known=len(publication),
        required_skills=_demand(required, size),
        preferred_skills=_demand(preferred, size),
        experience=tuple(
            ExperienceBand(minimum_years=years, postings=count)
            for years, count in sorted(experience.items())
        ),
        experience_unknown=unknown,
        technology_combinations=tuple(
            Combination(skills=pair, postings=count)
            for pair, count in sorted(
                technologies.items(), key=lambda item: (-item[1], item[0])
            )[:15]
        ),
        sample=tuple(citations),
        limitations=tuple(limits),
    )
