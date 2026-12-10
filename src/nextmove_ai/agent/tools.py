"""Allowlisted MCP schemas and bounded projections of service observations."""

import json
from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID

from pydantic import Field, ValidationError

from nextmove_ai.discovery.models import IndiaLocation
from nextmove_ai.mcp_server.models import Stage
from nextmove_ai.profile.vocabulary import VOCABULARY
from nextmove_ai.source_intelligence.access import policy_required
from nextmove_ai.trust.engine import has_risk_warning
from nextmove_ai.trust.models import Assessment

from .models import Error, Intent, Observation, ShortText, StrictModel
from .provider import AgentError


class Search(StrictModel):
    text: ShortText | None = None
    locations: tuple[IndiaLocation, ...] = Field(default=(), max_length=4)
    stage: Stage | None = None
    india_only: Literal[True] = True
    limit: int = Field(default=10, ge=1, le=15)
    min_monthly_stipend_inr: int | None = Field(default=None, ge=1, le=1_000_000)


class Listing(StrictModel):
    opportunity_id: UUID


class Rank(StrictModel):
    opportunity_ids: tuple[UUID, ...] = Field(min_length=1, max_length=15)
    method: Literal["keyword", "tfidf"] = "keyword"
    limit: int = Field(default=5, ge=1, le=10)
    strict: bool = False


class RoleQuery(StrictModel):
    role: ShortText | None = None
    india_only: Literal[True] = True
    early_career_only: bool = False


@dataclass(frozen=True)
class Tool:
    arguments: type[StrictModel]
    description: str


TOOLS = {
    "search_opportunities": Tool(
        Search,
        "Search active India listings by title or company. Use shorter title terms if a search is empty.",
    ),
    "get_opportunity_details": Tool(
        Listing, "Read source attribution and details for an observed opportunity ID."
    ),
    "rank_opportunities": Tool(
        Rank,
        "Rank a shortlist of previously observed opportunity IDs against reviewed profile evidence.",
    ),
    "check_opportunity_quality": Tool(
        Listing, "Check stored evidence and warnings for one observed opportunity ID."
    ),
    "analyze_skill_gaps": Tool(
        RoleQuery,
        "Read evidence gaps for a target role using an observed India cohort.",
    ),
    "get_market_skill_demand": Tool(
        RoleQuery, "Read market sample coverage and skill demand for a role."
    ),
    "recommend_projects": Tool(
        RoleQuery, "Recommend projects with milestones and citations for a target role."
    ),
    "get_project_evidence": Tool(
        StrictModel, "Read project and skill evidence references for the bound profile."
    ),
    "prepare_application_draft": Tool(
        Listing, "Preview an unsaved application draft for a reviewed listing."
    ),
    "prepare_interview": Tool(
        Listing, "Read listing-grounded practice prompts for a reviewed listing."
    ),
    "get_career_profile": Tool(StrictModel, "Read the bound professional profile."),
}


class ToolClient(Protocol):
    names: frozenset[str]
    default_role: str | None

    async def call(self, name: str, arguments: dict) -> dict: ...


def tool_specs(available: frozenset[str]) -> dict:
    """Include only operator-allowed, currently available tools in the planner context."""
    return {
        name: {
            "description": tool.description,
            "parameters": tool.arguments.model_json_schema(),
        }
        for name, tool in TOOLS.items()
        if name in available
    }


def prepare(
    client: ToolClient, name: str, raw: str, intent: Intent, seen: set[str]
) -> dict:
    if name not in TOOLS or name not in client.names:
        raise AgentError(
            Error(code="tool_unavailable", message="The requested tool is unavailable.")
        )
    try:
        arguments = TOOLS[name].arguments.model_validate_json(raw)
    except (ValidationError, ValueError):
        raise AgentError(
            Error(code="invalid_arguments", message="Tool arguments failed validation.")
        ) from None

    if isinstance(arguments, Search):
        # Explicit location and stage constraints inferred from the goal apply to every search.
        updates = {}
        if intent.location:
            updates["locations"] = (intent.location,)
        if intent.stage:
            updates["stage"] = intent.stage
        if intent.min_monthly_stipend_inr:
            updates["min_monthly_stipend_inr"] = max(
                intent.min_monthly_stipend_inr, arguments.min_monthly_stipend_inr or 0
            )
        arguments = arguments.model_copy(update=updates)
    if isinstance(arguments, Rank) and any(
        str(value) not in seen for value in arguments.opportunity_ids
    ):
        raise AgentError(
            Error(
                code="unknown_opportunity",
                message="Rank only previously observed opportunity IDs.",
            )
        )
    if isinstance(arguments, Listing) and str(arguments.opportunity_id) not in seen:
        raise AgentError(
            Error(
                code="unknown_opportunity",
                message="Use a previously observed opportunity ID.",
            )
        )
    if isinstance(arguments, RoleQuery):
        role = arguments.role or intent.role or client.default_role
        if not role:
            raise AgentError(
                Error(code="target_role_required", message="A target role is required.")
            )
        arguments = RoleQuery(role=role, early_career_only=arguments.early_career_only)
    return arguments.model_dump(mode="json", exclude_none=True)


def observe(step: int, name: str, value: dict) -> Observation:
    """Keep human evidence separate from what can influence downstream model decisions."""
    facts: list[dict] = []
    insight: dict = {}
    data: dict = {}
    if name == "search_opportunities":
        rows = value["opportunities"]
        insight["matches"] = len(rows)
        facts = [_listing(row, "id") for row in rows]
        data["ids"] = [str(UUID(row["id"])) for row in rows]
    elif name == "get_opportunity_details":
        facts = [
            _listing(value, "id")
            | {
                "sources": value["sources"][:3],
                "last_seen_at": value["last_seen_at"],
                "stale": value["stale"],
            }
        ]
        data["opportunity_id"] = str(UUID(value["id"]))
        insight["status"] = value["status"]
        if not policy_required():
            insight["description_excerpt"] = (value["description"] or "")[:420]
    elif name in {"prepare_application_draft", "prepare_interview"}:
        identifier = str(UUID(value["opportunity_id"]))
        facts = [_listing(value, "opportunity_id")]
        if name == "prepare_application_draft":
            insight = {"review_required": True, "draft": value.get("draft")}
        else:
            insight = {
                "practice_only": True,
                "questions": value.get("practice_questions", [])[:5],
            }
        insight["projects"] = value.get("projects", [])[:3]
        data = {"opportunity_id": identifier, "evidence_count": len(facts)}
    elif name == "rank_opportunities":
        rows = value["results"]
        facts = [
            _listing(row, "opportunity_id")
            | {
                "score": row["relevance_score"],
                "matching_skills": row["matching_skills"],
                "missing_skills": row["missing_skills"],
                "unknown_requirements": row["unknown_requirements"],
                "project_evidence": row["project_evidence"][:3],
            }
            for row in rows
        ]
        data["ids"] = [str(UUID(row["opportunity_id"])) for row in rows]
        insight = {"ranked": len(rows), "excluded": value["excluded_count"]}
    elif name == "check_opportunity_quality":
        report = Assessment.model_validate(value)
        risk_warning = has_risk_warning(report)
        facts = [
            {
                "check": item.check_id,
                "result": item.result,
                "explanation": item.explanation,
                "source": item.source.model_dump(mode="json"),
            }
            for item in (*report.trust, *report.quality)
        ]
        insight = {
            "opportunity_id": str(report.opportunity_id),
            "risk_warning": risk_warning,
            "quality_score": report.quality_score,
            "checked_at": report.checked_at.isoformat(),
            "verification": "Stored evidence. Current availability and legitimacy can require further verification.",
        }
        data["quality_checked_id"] = str(report.opportunity_id)
        data["risk_warning"] = risk_warning
    elif name in {
        "analyze_skill_gaps",
        "get_market_skill_demand",
        "recommend_projects",
    }:
        market = value.get("market", value)
        insight = {
            "sample_size": market["sample_size"],
            "coverage": market["coverage"],
            "observed_from": market["observed_from"],
            "observed_to": market["observed_to"],
            "sufficient_for_summary": market["sufficient_for_summary"],
        }
        facts = [
            {
                "skill": item["skill"],
                "postings": item["postings"],
                "examples": item["evidence"][:2],
            }
            for item in market["required_skills"][:5]
        ]
        if name == "analyze_skill_gaps":
            facts = value["gaps"][:8] + facts
        elif name == "recommend_projects":
            facts = value["projects"][:3]
        data["sample_size"] = int(market["sample_size"])
        data["evidence_count"] = len(facts)
        data["required_skills"] = [
            item["skill"]
            for item in market["required_skills"][:8]
            if item["skill"] in VOCABULARY
        ]
    else:
        insight = {"projects": len(value["projects"]), "skills": len(value["skills"])}
        facts = [
            {"skill": item["key"], "evidence": item["evidence"][:3]}
            for item in value["skills"][:8]
        ]
        if name == "get_project_evidence":
            facts = value["projects"][:8] + facts
        data = insight | {
            "skill_keys": [
                item["key"]
                for item in value["skills"][:12]
                if item["key"] in VOCABULARY
            ]
        }
        if name == "get_career_profile":
            insight |= {
                "background": value["information"],
                "preferences": value["preferences"],
                "reviewed_credentials": value["reviewed_credentials"][:8],
            }
    return Observation(
        step=step,
        tool=name,
        status="ok",
        insight=insight,
        evidence=tuple(facts),
        model_data=data,
    )


def _listing(row: dict, id_key: str) -> dict:
    return {
        "id": row[id_key],
        "title": row["title"],
        "company": row["company"],
        "location": row.get("location"),
        "source_url": row["source_url"],
        "application_url": row["application_url"],
    }


def fingerprint(name: str, args: dict) -> str:
    return f"{name}:{json.dumps(args, sort_keys=True)}"
