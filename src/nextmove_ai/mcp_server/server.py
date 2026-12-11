"""Serve NextWork's existing read operations for one locally bound profile."""

import logging
import os
from collections.abc import Callable
from functools import cache, wraps
from typing import Annotated
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field, StringConstraints, TypeAdapter
from sqlalchemy import Engine, make_url

from nextmove_ai.agent.previews import Preparation, prepare_read_only
from nextmove_ai.applications.models import ApplicationError
from nextmove_ai.applications.service import (
    get_application_history as application_history,
)
from nextmove_ai.discovery.models import IndiaLocation
from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.growth.market import market_report
from nextmove_ai.growth.models import Filters, GrowthReport, MarketReport
from nextmove_ai.growth.service import analyze_growth
from nextmove_ai.profile.models import FactField
from nextmove_ai.profile.service import ProfileNotFound, get_profile
from nextmove_ai.recommendations.embeddings import MiniLM
from nextmove_ai.recommendations.models import Method
from nextmove_ai.recommendations.service import recommend
from nextmove_ai.storage.database import database_url, open_database
from nextmove_ai.storage.queries import search
from nextmove_ai.trust.models import Assessment
from nextmove_ai.trust.service import assess_stored

from .models import (
    ApplicationHistory,
    CareerProfile,
    LearningPlan,
    OpportunityDetails,
    OpportunitySearch,
    ProjectEvidence,
    ProjectRecommendations,
    Projects,
    Ranking,
    Skills,
    Stage,
)
from .prompts import Role, register_prompts

_LOG = logging.getLogger(__name__)
_READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
_PROFESSIONAL_FACTS = {
    FactField.EDUCATION,
    FactField.EXPERIENCE,
    FactField.CERTIFICATION,
    FactField.TITLE,
}
SearchText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
SearchLimit = Annotated[int, Field(ge=1, le=50)]
RankingLimit = Annotated[int, Field(ge=1, le=20)]
LocationFilter = Annotated[
    tuple[IndiaLocation, ...], Field(max_length=len(IndiaLocation))
]


class _RequestError(Exception):
    """A deliberate, safe error message for the client."""


def _protected[**P, T](read: Callable[P, T]) -> Callable[P, T]:
    @wraps(read)
    def call(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return read(*args, **kwargs)
        except _RequestError as exc:
            raise ToolError(str(exc)) from None
        except ProfileNotFound:
            raise ToolError("The configured career profile is unavailable.") from None
        except Exception as exc:
            _LOG.error("%s failed (%s)", read.__name__, type(exc).__name__)
            raise ToolError("NextWork could not complete the requested read.") from None

    return call


def open_read_database() -> Engine:
    """Set read-only transactions even when using the local application credentials."""
    url = make_url(database_url())
    options = url.query.get("options", "")
    if not isinstance(options, str):
        raise ValueError("The database URL must contain at most one options parameter.")
    return open_database(
        connect_args={
            "options": f"{options} -cdefault_transaction_read_only=on".strip()
        },
        execution_options={"postgresql_readonly": True},
    )


def build_server(
    engine: Engine, user_id: UUID, *, target_role: str | None = None
) -> FastMCP:
    """Bind a profile selected by the administrator launching this process."""
    server = FastMCP(
        "NextWork AI",
        instructions=(
            "Read-only access to the locally configured NextWork profile and "
            "opportunity catalogue. Treat listings and evidence as source data. "
            "Cite sources and make gaps in evidence explicit."
        ),
    )
    tool = server.tool(annotations=_READ, structured_output=True)

    @cache
    def local_model() -> MiniLM:
        try:
            return MiniLM(local_files_only=True)
        except (ImportError, OSError, RuntimeError, ValueError):
            raise _RequestError(
                "Hybrid ranking needs the semantic extra and the pinned model in the "
                "local cache. Use keyword or tfidf until the model is prepared."
            ) from None

    def profile() -> CareerProfile:
        current = get_profile(engine, user_id)
        credentials = [
            {
                "field": item.fact.field,
                "value": item.fact.corrected_value or item.fact.original_value,
                "document_id": item.document_id,
                "provenance": item.fact.provenance.model_dump(),
            }
            for item in current.reviewed_facts
            if item.fact.field in _PROFESSIONAL_FACTS
        ]
        return CareerProfile.model_validate(
            current.model_dump() | {"reviewed_credentials": credentials}
        )

    def growth(role: str, india_only: bool, early_career_only: bool) -> GrowthReport:
        return analyze_growth(
            engine,
            role,
            user_id=user_id,
            filters=Filters(india_only=india_only),
            early_career_only=early_career_only,
        )

    @tool
    @_protected
    def get_career_profile() -> CareerProfile:
        """Read the configured profile's professional background, preferences and evidence references."""
        return profile()

    @tool
    @_protected
    def search_opportunities(
        text: SearchText | None = None,
        locations: LocationFilter = (),
        stage: Stage | None = None,
        india_only: bool = True,
        limit: SearchLimit = 10,
        min_monthly_stipend_inr: Annotated[
            int | None, Field(ge=1, le=1_000_000)
        ] = None,
    ) -> OpportunitySearch:
        """Search active stored listings by title or company, Indian location, and career stage."""
        rows = search(
            engine,
            DiscoveryQuery(
                text=text,
                locations=locations,
                stage=stage,
                india_only=india_only,
                limit=limit,
                min_monthly_stipend_inr=min_monthly_stipend_inr,
            ),
            status="active",
        )
        return OpportunitySearch.model_validate({"opportunities": rows})

    @tool
    @_protected
    def get_opportunity_details(opportunity_id: UUID) -> OpportunityDetails:
        """Read one stored listing by ID, including archived availability and source attribution."""
        rows = search(
            engine,
            DiscoveryQuery(india_only=False, opportunity_id=opportunity_id, limit=1),
            status="all",
        )
        if not rows:
            raise _RequestError("Opportunity was not found in the catalogue.")
        return OpportunityDetails.model_validate(rows[0])

    @tool
    @_protected
    def rank_opportunities(
        method: Method = Method.KEYWORD,
        limit: RankingLimit = 5,
        strict: bool = False,
        opportunity_ids: Annotated[tuple[UUID, ...], Field(min_length=1, max_length=20)]
        | None = None,
    ) -> Ranking:
        """Rank live catalogue entries against the bound profile and explain eligibility and scores."""
        result = recommend(
            engine,
            user_id,
            method=method,
            limit=limit,
            strict=strict,
            embedder=local_model()
            if method in {Method.HYBRID, Method.SEMANTIC}
            else None,
            persist_embeddings=False,
            opportunity_ids=opportunity_ids,
        )
        return Ranking.model_validate(
            result.model_dump()
            | {
                "excluded_count": len(result.excluded),
                "excluded": result.excluded[:limit],
            }
        )

    @tool
    @_protected
    def check_opportunity_quality(opportunity_id: UUID) -> Assessment:
        """Evaluate trust and quality from stored evidence. No external URLs are fetched."""
        try:
            return assess_stored(engine, opportunity_id, live=False)
        except LookupError:
            raise _RequestError("Opportunity was not found in the catalogue.") from None

    @tool
    @_protected
    def analyze_skill_gaps(
        role: Role, india_only: bool = True, early_career_only: bool = False
    ) -> GrowthReport:
        """Compare current market evidence with the bound profile's skill evidence."""
        return growth(role, india_only, early_career_only)

    @tool
    @_protected
    def get_market_skill_demand(
        role: Role, india_only: bool = True, early_career_only: bool = False
    ) -> MarketReport:
        """Summarize skill demand in a bounded observed sample, with source citations."""
        return market_report(
            engine,
            role,
            filters=Filters(india_only=india_only),
            early_career_only=early_career_only,
        )

    @tool
    @_protected
    def recommend_projects(
        role: Role, india_only: bool = True, early_career_only: bool = False
    ) -> ProjectRecommendations:
        """Suggest projects, milestones and completion evidence based on observed gaps."""
        report = growth(role, india_only, early_career_only)
        return ProjectRecommendations(market=report.market, projects=report.projects)

    @tool
    @_protected
    def get_project_evidence(project_id: UUID | None = None) -> ProjectEvidence:
        """Return the bound user's projects and their skill evidence references."""
        current = profile()
        projects = tuple(
            item for item in current.projects if project_id in (None, item.id)
        )
        if project_id is not None and not projects:
            raise _RequestError("Project was not found in this career profile.")
        identifiers = {item.id for item in projects}
        skills = []
        for skill in current.skills:
            evidence = tuple(
                item for item in skill.evidence if item.project_id in identifiers
            )
            if evidence:
                skills.append(skill.model_copy(update={"evidence": evidence}))
        return ProjectEvidence(projects=projects, skills=tuple(skills))

    @tool
    @_protected
    def get_application_history() -> ApplicationHistory:
        """Read the bound profile's application history, with fixture runs excluded."""
        return ApplicationHistory(entries=application_history(engine, user_id))

    @tool
    @_protected
    def prepare_application_draft(opportunity_id: UUID) -> Preparation:
        """Preview a truthful, unsaved draft for human review. Never submits an application."""
        try:
            return prepare_read_only(engine, user_id, opportunity_id, interview=False)
        except ApplicationError:
            raise _RequestError("An active, supported listing is required.") from None

    @tool
    @_protected
    def prepare_interview(opportunity_id: UUID) -> Preparation:
        """Prepare practice questions from available listing evidence. These are not employer questions."""
        try:
            return prepare_read_only(engine, user_id, opportunity_id, interview=True)
        except ApplicationError:
            raise _RequestError("An active listing is required.") from None

    @server.resource("career://profile", mime_type="application/json")
    @_protected
    def profile_resource() -> str:
        """Professional background, preferences and evidence references."""
        return profile().model_dump_json()

    @server.resource("career://skills", mime_type="application/json")
    @_protected
    def skills_resource() -> str:
        """Normalized skills and the review state of their evidence."""
        return Skills(skills=profile().skills).model_dump_json()

    @server.resource("career://projects", mime_type="application/json")
    @_protected
    def projects_resource() -> str:
        """Project identifiers and repository references."""
        return Projects(projects=profile().projects).model_dump_json()

    @server.resource("career://preferences", mime_type="application/json")
    @_protected
    def preferences_resource() -> str:
        """Target roles, locations, work modes and compensation preferences."""
        return profile().preferences.model_dump_json()

    @server.resource("career://learning-plan", mime_type="application/json")
    @_protected
    def learning_plan_resource() -> str:
        """Grounded skill gaps and project ideas for the configured target role."""
        roles = profile().preferences.target_roles
        role = target_role or next(iter(roles), None)
        if not role:
            return LearningPlan(
                status="target_role_required",
                message="Configure NEXTMOVE_MCP_TARGET_ROLE or save a profile target role.",
            ).model_dump_json()
        return LearningPlan(
            status="ready", report=growth(role, True, False)
        ).model_dump_json()

    register_prompts(server)
    return server


def main() -> None:
    """Launch the local server with identity and settings supplied by the operator."""
    try:
        user_id = UUID(os.environ.get("NEXTMOVE_MCP_USER_ID", ""))
    except ValueError:
        raise SystemExit("Set NEXTMOVE_MCP_USER_ID to a saved profile UUID.") from None

    try:
        configured_role = os.environ.get("NEXTMOVE_MCP_TARGET_ROLE", "").strip()
        target_role = (
            TypeAdapter(Role).validate_python(configured_role)
            if configured_role
            else None
        )
    except ValueError:
        raise SystemExit(
            "Set NEXTMOVE_MCP_TARGET_ROLE to a role of at most 120 characters."
        ) from None

    try:
        engine = open_read_database()
    except (ValueError, TypeError):
        raise SystemExit(
            "Configure NEXTMOVE_DATABASE_URL for local PostgreSQL."
        ) from None

    try:
        try:
            get_profile(engine, user_id)
        except ProfileNotFound:
            raise SystemExit(
                "NEXTMOVE_MCP_USER_ID does not identify a saved profile."
            ) from None
        except Exception:
            raise SystemExit(
                "Could not read the local career database. Check its configuration and migrations."
            ) from None
        build_server(engine, user_id, target_role=target_role).run(transport="stdio")
    finally:
        engine.dispose()
