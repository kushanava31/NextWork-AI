"""Grounded, read-only preparations shared with MCP."""

from uuid import UUID

from pydantic import BaseModel, HttpUrl
from sqlalchemy import Engine

from nextmove_ai.applications.forms import draft_answer
from nextmove_ai.applications.service import _listing
from nextmove_ai.applications.targets import target_from_record
from nextmove_ai.profile.models import EvidenceKind, ReviewState
from nextmove_ai.profile.service import get_profile
from nextmove_ai.profile.vocabulary import VOCABULARY, find_skills


class ReferencedProject(BaseModel):
    title: str
    matching_skills: tuple[str, ...]


class Preparation(BaseModel):
    opportunity_id: UUID
    title: str
    company: str
    source_url: HttpUrl
    application_url: HttpUrl
    review_required: bool = True
    draft: str | None = None
    practice_questions: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()
    projects: tuple[ReferencedProject, ...] = ()


def prepare_read_only(
    engine: Engine, user_id: UUID, opportunity_id: UUID, *, interview: bool
) -> Preparation:
    row = _listing(engine, opportunity_id)
    profile = get_profile(engine, user_id)
    topics = tuple(
        sorted(
            {
                VOCABULARY[key].name
                for key in find_skills(f"{row['title']}\n{row['description'] or ''}")
                if key in VOCABULARY
            }
        )[:5]
    )
    questions = (
        tuple(
            f"How would you apply {topic} to a project you can explain and verify?"
            for topic in topics
        )
        if interview
        else ()
    )
    project_skills: dict[UUID, set[str]] = {}
    for skill in profile.skills:
        if skill.name in topics:
            for evidence in skill.evidence:
                if (
                    evidence.project_id
                    and evidence.kind == EvidenceKind.PROJECT
                    and evidence.state == ReviewState.ACCEPTED
                ):
                    project_skills.setdefault(evidence.project_id, set()).add(
                        skill.name
                    )
    return Preparation(
        opportunity_id=opportunity_id,
        title=row["title"],
        company=row["company"],
        source_url=row["source_url"],
        application_url=row["application_url"],
        draft=draft_answer(target_from_record(row), row["description"], profile)
        if not interview
        else None,
        practice_questions=questions,
        topics=topics,
        projects=tuple(
            ReferencedProject(
                title=project.title,
                matching_skills=tuple(sorted(project_skills[project.id])),
            )
            for project in profile.projects
            if project.id in project_skills
        )[:3],
    )
