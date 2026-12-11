"""Conservative role cohorts and source-backed demand counts."""

import re
from collections import Counter, defaultdict
from itertools import combinations

from sqlalchemy import Engine

from nextmove_ai.recommendations.eligibility import Requirements, extract_requirements
from nextmove_ai.recommendations.models import Listing
from nextmove_ai.recommendations.skill_signals import skill_mentions

from .models import (
    Citation,
    Combination,
    Coverage,
    Demand,
    DistributionBucket,
    ExperienceBand,
    Filters,
    MarketField,
    MarketReport,
    SkillShareChange,
)
from .retrieval import catalogue

_ROLE_FAMILIES = {
    "software engineer": r"\b(?:software (?:development )?(?:engineer|developer)|backend engineer|frontend engineer|full[- ]stack engineer)\b",
    "backend engineer": r"\b(?:back[- ]?end (?:software )?(?:engineer|developer)|(?:engineer|developer) [^,\n]{0,18},?\s*(?:model )?api(?: platform)?)\b",
    "frontend engineer": r"\b(?:front[- ]?end (?:software )?(?:engineer|developer)|(?:engineer|developer) [^,\n]{0,18},?\s*front[- ]?end)\b",
    "data scientist": r"\bdata scientist\b",
    "ml engineer": r"\b(?:machine learning (?:operations )?engineer|ml engineer|ai engineer|inference engineer)\b",
    "data engineer": r"\b(?:data engineer|data platform engineer|analytics engineer)\b",
    "security analyst": r"\b(?:cybersecurity|security analyst|security engineer)\b",
    "mobile developer": r"\b(?:mobile developer|android developer|ios developer|flutter engineer)\b",
    "devops engineer": r"\b(?:devops|site reliability|deployment engineer|platform engineer)\b",
}
_ROLE_ALIASES = {
    "software developer": "software engineer",
    "software engineering": "software engineer",
    "backend developer": "backend engineer",
    "frontend developer": "frontend engineer",
    "machine learning engineer": "ml engineer",
}
_DURATION = re.compile(
    r"\b(?:duration[: ]+|internship (?:lasts|duration is) )([1-9]\d?)\s*(-?\s*(?:weeks?|months?))\b",
    re.I,
)
_MONTHLY = re.compile(r"\b(?:month|monthly|per month)\b", re.I)
_ANNUAL = re.compile(r"\b(?:year|annual|annually|per year)\b", re.I)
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


def _distributions(
    rows: list[dict], reports: list[tuple[Listing, Requirements]], minimum: int
) -> tuple[MarketField, ...]:
    counts = {
        "geography": Counter(),
        "compensation_inr_monthly": Counter(),
        "compensation_inr_annual": Counter(),
        "internship_duration": Counter(),
        "academic_eligibility": Counter(),
        "observed_month": Counter(),
    }
    denominators = {field: len(rows) for field in counts}
    denominators["internship_duration"] = 0
    for row, (listing, requirements) in zip(rows, reports, strict=True):
        city = (
            listing.india_locations[0] if listing.india_locations else listing.country
        )
        if city:
            counts["geography"][str(city)] += 1
        if listing.employment_type == "internship":
            denominators["internship_duration"] += 1
            duration = _DURATION.search(listing.description or "")
            if duration:
                counts["internship_duration"][
                    f"{duration[1]} {duration[2].strip('- ').lower().rstrip('s')}"
                ] += 1
        grade = (
            "graduation year stated"
            if requirements.graduation_lines
            else "qualification stated"
            if requirements.qualifications
            else None
        )
        if grade:
            counts["academic_eligibility"][grade] += 1
        if row["last_seen_at"]:
            counts["observed_month"][row["last_seen_at"].strftime("%Y-%m")] += 1
        for field, period, cutoffs in (
            ("compensation_inr_monthly", _MONTHLY, (10000, 20000, 35000)),
            ("compensation_inr_annual", _ANNUAL, (400000, 800000, 1500000)),
        ):
            amounts = [
                pay.minimum
                for pay in listing.compensation
                if pay.currency == "INR"
                and pay.minimum is not None
                and period.search(pay.interval or "")
            ]
            if amounts:
                value = min(amounts)
                band = next(
                    (
                        f"{low:,}–{high - 1:,}"
                        for low, high in zip((0, *cutoffs), cutoffs)
                        if low <= value < high
                    ),
                    f"{cutoffs[-1]:,}+",
                )
                counts[field][band] += 1
    return tuple(
        MarketField(
            field=field,
            known=counter.total(),
            missing_share=1 - counter.total() / denominators[field]
            if denominators[field]
            else None,
            buckets=tuple(
                DistributionBucket(label=key, postings=count)
                for key, count in sorted(counter.items())
            )
            if counter.total() >= minimum
            else (),
        )
        for field, counter in counts.items()
    )


def _skill_changes(
    periods: dict[str, list[set[str]]], minimum: int
) -> tuple[SkillShareChange, ...]:
    qualified = sorted(
        month for month, cohort in periods.items() if len(cohort) >= minimum
    )
    if len(qualified) < 2:
        return ()
    previous, latest = qualified[-2:]
    sizes = len(periods[previous]), len(periods[latest])
    earlier = Counter(skill for posting in periods[previous] for skill in posting)
    later = Counter(skill for posting in periods[latest] for skill in posting)
    differences = []
    for skill in earlier.keys() | later.keys():
        before, after = earlier[skill] / sizes[0], later[skill] / sizes[1]
        differences.append(
            SkillShareChange(
                skill=skill,
                previous_month=previous,
                latest_month=latest,
                previous_postings=sizes[0],
                latest_postings=sizes[1],
                previous_share=before,
                latest_share=after,
                change_percentage_points=100 * (after - before),
            )
        )
    return tuple(
        sorted(
            differences, key=lambda row: (-abs(row.change_percentage_points), row.skill)
        )[:15]
    )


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
    reports = []
    first_seen_cohorts = defaultdict(list)
    for row in rows:
        listing = Listing.model_validate(row)
        req = extract_requirements(listing)
        reports.append((listing, req))
        sources = {
            (item["provider"], item["board"])
            for item in row["sources"]
            if item["available"]
        }
        coverage.update(sources)
        citations.append(_citation(row, listing.description or ""))
        required_excerpts, optional_excerpts = {}, {}
        for mention in skill_mentions(
            listing.description or "", listing.eligibility_requirements
        ):
            if mention.signal == "required":
                required_excerpts.setdefault(mention.skill, mention.excerpt)
            elif mention.signal == "preferred":
                optional_excerpts.setdefault(mention.skill, mention.excerpt)
        for skill, excerpt in required_excerpts.items():
            required[skill].append(_citation(row, excerpt))
        for skill in optional_excerpts.keys() - required_excerpts.keys():
            preferred[skill].append(_citation(row, optional_excerpts[skill]))
        technologies.update(combinations(sorted(required_excerpts), 2))
        if observed_first := row.get("first_seen_at"):
            first_seen_cohorts[observed_first.strftime("%Y-%m")].append(
                set(required_excerpts)
            )
        if req.experience_min is not None:
            experience[req.experience_min] += 1
        else:
            unknown += 1

    size = len(rows)
    observations = [citation.observed_at for citation in citations]
    publication = [row["published_at"] for row in rows if row["published_at"]]
    limits = [
        "This is an observed sample from the selected ATS boards, and coverage is incomplete for the Indian job market.",
        "Skill counts use the shared vocabulary and explicit wording. Alternatives count as mentions, and pairs are co-mentions rather than joint obligations.",
        "Distribution buckets require the minimum number of known values. Observation month uses last seen dates for this sample, so it does not measure historical demand changes.",
        "Skill share changes compare first-seen monthly cohorts within this currently visible sample. Older expired postings may be absent.",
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
        distributions=_distributions(rows, reports, min_sample),
        observed_skill_changes=_skill_changes(first_seen_cohorts, min_sample),
        sample=tuple(citations),
        limitations=tuple(limits),
    )
