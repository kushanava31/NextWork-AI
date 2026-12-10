"""Deterministic routing and read-only career plans."""

import json
import re
from uuid import UUID

from nextmove_ai.discovery.models import IndiaLocation

from .models import Decision, Intent, Observation

_WORD = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I)
_DENIED = re.compile(
    r"\b(?:send|submit|delete|upload|email|publish|revoke|authorize|approve)\b", re.I
)
_LOCATIONS = {
    "bangalore": IndiaLocation.BENGALURU,
    "bengaluru": IndiaLocation.BENGALURU,
    "hyderabad": IndiaLocation.HYDERABAD,
    "pune": IndiaLocation.PUNE,
    "mumbai": IndiaLocation.MUMBAI,
    "delhi": IndiaLocation.DELHI_NCR,
    "chennai": IndiaLocation.CHENNAI,
    "kolkata": IndiaLocation.KOLKATA,
    "ahmedabad": IndiaLocation.AHMEDABAD,
    "remote india": IndiaLocation.REMOTE_INDIA,
    "remote in india": IndiaLocation.REMOTE_INDIA,
}
_ROLES = (
    "machine learning",
    "data science",
    "data engineering",
    "backend",
    "frontend",
    "software",
    "cybersecurity",
    "devops",
    "cloud",
    "product",
    "python",
)


def explicit_ids(goal: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(str(UUID(item)) for item in _WORD.findall(goal)))[:5]


def infer_intent(goal: str, history: dict) -> Intent:
    text = goal.casefold()
    prior = (
        history.get("previous_intent") or {}
        if re.search(r"\b(?:also|instead|those|same|what about|these)\b", text)
        else {}
    )
    objective = "unsupported"
    if not _DENIED.search(text):
        if re.search(
            r"\b(?:interview practice|mock interview|interview prep|practice questions|prepare for (?:my |an )?interview)\b",
            text,
        ):
            objective = "interview"
        elif re.search(
            r"\b(?:application draft|draft (?:an |my )?application|prepare (?:an |my )?application)\b",
            text,
        ):
            objective = "application"
        elif re.search(r"\b(?:compare|evaluate|assess|check)\b", text) and (
            explicit_ids(text) or history.get("previous_opportunity_ids")
        ):
            objective = "evaluation"
        elif re.search(
            r"\b(?:gaps?|learning plan|recommend projects?|portfolio projects?|project (?:should i|i should) build|what should i learn|what skills should i prioritize)\b",
            text,
        ):
            objective = "projects"
        elif re.search(
            r"\b(?:my profile|career profile|my skills|my project evidence)\b", text
        ):
            objective = "profile"
        elif re.search(
            r"\b(?:internships?|jobs?|roles?|opportunities|fresher|freshers)\b", text
        ):
            objective = "opportunities"
        elif prior:
            objective = prior.get("objective", "unsupported")
    role = next(
        (role for role in _ROLES if re.search(rf"\b{re.escape(role)}\b", text)),
        prior.get("role"),
    )
    if re.search(r"\b(?:ai/ml|ml|artificial intelligence)\b", text) and role is None:
        role = "machine learning"
    location = next(
        (
            loc
            for name, loc in _LOCATIONS.items()
            if re.search(rf"\b{re.escape(name)}\b", text)
        ),
        prior.get("location"),
    )
    if not location and "remote" in text and re.search(r"\b(?:india|indian)\b", text):
        location = IndiaLocation.REMOTE_INDIA
    stipend = re.search(
        r"(?:stipend|pay)\s*(?:(of|above|at least|minimum) )?(?:₹|inr\s*)?([\d,]+)\s*(?:/\s*month|monthly|per month)\b",
        text,
        re.I,
    )
    amount = int(stipend[2].replace(",", "")) if stipend else None
    if amount is not None and stipend[1] == "above":
        amount += 1
    return Intent(
        objective=objective,
        role=role,
        location=location,
        stage="internship"
        if re.search(r"\binternships?\b", text)
        else "fresher"
        if re.search(r"\bfreshers?\b", text)
        else prior.get("stage"),
        check_quality=objective == "evaluation"
        or bool(re.search(r"\b(?:legit(?:imate)?|genuine|trust|scam|quality)\b", text)),
        match_projects=bool(re.search(r"\b(?:match|fit|rank)\b", text)),
        analyze_gaps=objective == "projects"
        or bool(
            re.search(r"\b(?:skill gaps?|what (?:i need |do i need )?to learn)\b", text)
        ),
        min_monthly_stipend_inr=amount if amount and amount <= 1_000_000 else None,
    )


def workflow_steps(
    intent: Intent,
    observed: list[Observation],
    targets: tuple[str, ...],
    *,
    fallback: bool = True,
) -> tuple[str, dict] | None:
    calls = {item.tool for item in observed}
    valid = [item for item in observed if item.status == "ok"]
    shortlist = next(
        (
            item.model_data["ids"]
            for item in reversed(valid)
            if item.tool == "search_opportunities" and item.model_data["ids"]
        ),
        [],
    )
    search_args = {"text": intent.role} if intent.role else {}
    if intent.objective == "profile":
        return ("get_career_profile", {}) if not calls else None
    if intent.objective == "projects":
        for tool in (
            "get_project_evidence",
            "analyze_skill_gaps",
            "recommend_projects",
        ):
            if tool not in calls:
                return tool, {}
        return None
    if intent.objective in {"evaluation", "application", "interview"}:
        if not targets:
            return None
        if intent.objective == "application":
            return (
                ("prepare_application_draft", {"opportunity_id": targets[0]})
                if not calls
                else None
            )
        if intent.objective == "interview":
            return (
                ("prepare_interview", {"opportunity_id": targets[0]})
                if not calls
                else None
            )
        for index, target in enumerate(targets[:2]):
            for name in ("get_opportunity_details", "check_opportunity_quality"):
                if sum(item.tool == name for item in observed) <= index:
                    return name, {"opportunity_id": target}
        known = [
            item.model_data["opportunity_id"]
            for item in valid
            if item.tool == "get_opportunity_details"
        ]
        if known and "rank_opportunities" not in calls:
            return "rank_opportunities", {
                "opportunity_ids": known,
                "strict": True,
            }
        return None
    if intent.objective != "opportunities":
        return None
    if "search_opportunities" not in calls:
        return "search_opportunities", search_args
    if (
        not shortlist
        and fallback
        and intent.role
        and sum(item.tool == "search_opportunities" for item in observed) == 1
    ):
        # Keep the requested role constraint even when the first search is empty.
        alternate = {
            "machine learning": "ML Engineer",
            "backend": "back-end",
            "frontend": "front-end",
        }.get(intent.role)
        if alternate:
            return "search_opportunities", {"text": alternate}
    if shortlist and intent.match_projects and "rank_opportunities" not in calls:
        return "rank_opportunities", {"opportunity_ids": shortlist[:5], "strict": True}
    if shortlist and intent.check_quality:
        if sum(item.tool == "check_opportunity_quality" for item in observed) < len(
            shortlist[:3]
        ):
            position = sum(
                item.tool == "check_opportunity_quality" for item in observed
            )
            return "check_opportunity_quality", {"opportunity_id": shortlist[position]}
    if intent.analyze_gaps and "analyze_skill_gaps" not in calls:
        return "analyze_skill_gaps", {}
    return None


def next_decision(name: str, arguments: dict) -> Decision:
    return Decision(
        action="tool",
        tool=name,
        arguments_json=json.dumps(arguments),
        evidence_steps=[],
    )
