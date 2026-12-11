"""Evidence graph projected from the owner-scoped relational profile."""

from uuid import UUID

from pydantic import BaseModel

from nextmove_ai.growth.models import Citation, GrowthReport

from .models import DocumentSummary, ProfileView
from .taxonomy import SkillRelationship, relationships
from .vocabulary import find_skills


class EvidenceEdge(BaseModel):
    skill: str
    relation: str
    evidence_id: UUID
    project_id: UUID | None
    document_id: UUID | None
    origin: str
    method: str
    page: int | None
    line: int | None
    source_url: str | None


class MarketEvidenceEdge(BaseModel):
    relationship: str
    subject: str
    skill: str
    source: Citation


class CareerGraph(BaseModel):
    user_id: UUID
    career_goals: tuple[str, ...]
    relationships: tuple[SkillRelationship, ...]
    evidence: tuple[EvidenceEdge, ...]
    documents: tuple[DocumentSummary, ...]
    market_evidence: tuple[MarketEvidenceEdge, ...] = ()


def evidence_graph(
    profile: ProfileView,
    documents: tuple[DocumentSummary, ...],
    report: GrowthReport | None = None,
) -> CareerGraph:
    edges = tuple(
        EvidenceEdge(
            skill=skill.key,
            relation=evidence.kind.value,
            evidence_id=evidence.id,
            project_id=evidence.project_id,
            document_id=evidence.document_id,
            origin=evidence.provenance.origin,
            method=evidence.provenance.method,
            page=evidence.provenance.page,
            line=evidence.provenance.line,
            source_url=str(evidence.provenance.url)
            if evidence.provenance.url
            else None,
        )
        for skill in profile.skills
        for evidence in skill.evidence
        if evidence.state == "accepted"
    )
    market_edges = []
    if report:
        for demand in report.market.required_skills:
            market_edges.extend(
                MarketEvidenceEdge(
                    relationship="opportunity_requires",
                    subject=str(source.opportunity_id),
                    skill=demand.skill,
                    source=source,
                )
                for source in demand.evidence
            )
        for project in report.projects:
            market_edges.extend(
                MarketEvidenceEdge(
                    relationship="project_addresses",
                    subject=str(project.project_key),
                    skill=skill,
                    source=source,
                )
                for skill in project.addresses
                for source in project.motivated_by
                if skill in find_skills(source.excerpt)
            )
    return CareerGraph(
        user_id=profile.user_id,
        career_goals=profile.preferences.target_roles,
        relationships=relationships({skill.key for skill in profile.skills}),
        evidence=edges,
        documents=documents,
        market_evidence=tuple(market_edges),
    )
