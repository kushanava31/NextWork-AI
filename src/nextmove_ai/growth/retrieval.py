"""Maintain public passage indexes and retrieve evidence with shared metadata filters."""

from collections import Counter
from collections.abc import Sequence
from hashlib import sha256
from uuid import UUID

import numpy as np
from sqlalchemy import Engine, case, delete, exists, func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.profile.vocabulary import find_skills
from nextmove_ai.recommendations.embeddings import DIMENSIONS, Embedder
from nextmove_ai.source_intelligence.access import visible_source
from nextmove_ai.storage.database import lock_writes
from nextmove_ai.storage.queries import search
from nextmove_ai.storage.schema import OpportunityRow, OpportunitySourceRow

from .chunking import chunk_document
from .models import Filters, IndexResult, Passage, Retrieval, RetrievalMethod
from .schema import GrowthChunk
from .text import topical_terms

_RRF_CONSTANT = 20
_ENGLISH = literal_column("'english'::regconfig")


def catalogue(engine: Engine, filters: Filters) -> list[dict]:
    rows = search(
        engine,
        DiscoveryQuery(
            india_only=filters.india_only,
            locations=(filters.location,) if filters.location else (),
            limit=0,
        ),
        status="active",
    )
    selected = (
        set(filters.opportunity_ids) if filters.opportunity_ids is not None else None
    )
    return [
        row
        for row in rows
        if (selected is None or row["id"] in selected)
        and (
            filters.provider is None
            or row["sources"][0]["provider"] == filters.provider
        )
        and (
            filters.company is None
            or filters.company.casefold() in row["company"].casefold()
        )
        and (
            filters.employment_type is None
            or row["employment_type"] == filters.employment_type
        )
    ]


def _index_rows(rows: list[dict]) -> list[dict]:
    result = []
    for row in rows:
        source = row["sources"][0]
        for chunk in chunk_document(row["description"] or ""):
            keywords = " ".join(sorted(find_skills(f"{row['title']} {chunk.text}")))
            text = f"{row['title']}\n{chunk.heading}\n{keywords}\n{chunk.text}"
            result.append(
                {
                    "opportunity_id": row["id"],
                    "ordinal": chunk.ordinal,
                    "title": row["title"],
                    "heading": chunk.heading,
                    "start": chunk.start,
                    "end": chunk.end,
                    "excerpt": chunk.text,
                    "keywords": keywords,
                    "digest": sha256(text.encode()).hexdigest(),
                    "source_url": row["source_url"],
                    "provider": source["provider"],
                    "board": source["board"],
                    "observed_at": row["last_seen_at"],
                    "embedding_model": None,
                    "embedding": None,
                }
            )
    return result


def _encode(embedder: Embedder, texts: Sequence[str]):
    matrix = np.asarray(embedder.encode(texts), dtype=np.float32)
    if (
        matrix.shape != (len(texts), DIMENSIONS)
        or not np.isfinite(matrix).all()
        or not (np.linalg.norm(matrix, axis=1) > 0).all()
    ):
        raise ValueError("The embedder returned invalid or zero passage vectors.")
    return matrix


def refresh_index(engine: Engine, *, embedder: Embedder | None = None) -> IndexResult:
    """Reindex public descriptions. Reuse vectors only when the text and model agree."""
    snapshots = catalogue(engine, Filters(india_only=False))
    rows = _index_rows(snapshots)
    with Session(engine) as session:
        previous = {
            (row.opportunity_id, row.ordinal): (
                row.digest,
                row.embedding_model,
                row.embedding,
            )
            for row in session.scalars(select(GrowthChunk))
        }
    missing = []
    for row in rows:
        stored = previous.get((row["opportunity_id"], row["ordinal"]))
        if (
            stored
            and stored[0] == row["digest"]
            and (not embedder or stored[1] == embedder.key)
        ):
            row["embedding_model"], row["embedding"] = stored[1:]
        if embedder and row["embedding"] is None:
            missing.append(row)

    if embedder:
        for offset in range(0, len(missing), 96):
            batch = missing[offset : offset + 96]
            vectors = _encode(
                embedder,
                [
                    f"{item['title']}\n{item['heading']}\n{item['keywords']}\n{item['excerpt']}"
                    for item in batch
                ],
            )
            for row, vector in zip(batch, vectors, strict=True):
                row["embedding_model"], row["embedding"] = embedder.key, vector

    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        current = {
            row.id: (row.last_seen_at, row.canonical_source_url)
            for row in session.scalars(
                select(OpportunityRow).where(
                    OpportunityRow.status == "active",
                    exists(
                        select(1)
                        .select_from(OpportunitySourceRow)
                        .where(
                            OpportunitySourceRow.opportunity_id == OpportunityRow.id,
                            OpportunitySourceRow.source_url
                            == OpportunityRow.canonical_source_url,
                            visible_source(indexing=True),
                        )
                    ),
                )
            )
        }
        valid_ids = {
            row["id"]
            for row in snapshots
            if current.get(row["id"]) == (row["last_seen_at"], row["source_url"])
        }
        ready = [row for row in rows if row["opportunity_id"] in valid_ids]
        counts: dict[UUID, int] = dict.fromkeys(valid_ids, 0)
        for row in ready:
            counts[row["opportunity_id"]] += 1
        existing_ids = {identifier for identifier, _ in previous}
        for identifier, count in counts.items():
            if (identifier, count) in previous:
                session.execute(
                    delete(GrowthChunk).where(
                        GrowthChunk.opportunity_id == identifier,
                        GrowthChunk.ordinal >= count,
                    )
                )
        retired = existing_ids - current.keys()
        if retired:
            session.execute(
                delete(GrowthChunk).where(GrowthChunk.opportunity_id.in_(retired))
            )
        if ready:
            statement = insert(GrowthChunk)
            updates = {
                key: statement.excluded[key]
                for key in ready[0]
                if key not in {"opportunity_id", "ordinal"}
            }
            if embedder is None:
                keep_vector = (
                    GrowthChunk.digest == statement.excluded.digest
                ) & GrowthChunk.embedding.is_not(None)
                updates["embedding"] = case(
                    (keep_vector, GrowthChunk.embedding),
                    else_=statement.excluded.embedding,
                )
                updates["embedding_model"] = case(
                    (keep_vector, GrowthChunk.embedding_model),
                    else_=statement.excluded.embedding_model,
                )
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=[GrowthChunk.opportunity_id, GrowthChunk.ordinal],
                    set_=updates,
                ),
                ready,
            )
    return IndexResult(
        opportunities=sum(count > 0 for count in counts.values()),
        chunks=len(ready),
        embeddings_computed=len(missing),
        skipped_changed=len(snapshots) - len(valid_ids),
    )


def _passage(chunk: GrowthChunk, row: dict, score: float) -> Passage:
    return Passage(
        opportunity_id=chunk.opportunity_id,
        ordinal=chunk.ordinal,
        title=chunk.title,
        company=row["company"],
        heading=chunk.heading,
        excerpt=chunk.excerpt,
        start=chunk.start,
        end=chunk.end,
        source_url=chunk.source_url,
        provider=chunk.provider,
        board=chunk.board,
        observed_at=row["sources"][0]["last_seen_at"],
        score=score,
    )


def _ranked_passages(
    lexical: list[Passage],
    semantic: list[Passage],
    method: RetrievalMethod,
    limit: int,
) -> tuple[Passage, ...]:
    if method == RetrievalMethod.KEYWORD:
        candidates = lexical
    elif method == RetrievalMethod.SEMANTIC:
        candidates = semantic
    else:
        scores: dict[tuple[UUID, int], float] = {}
        by_key = {}
        for ranking in (lexical, semantic):
            for position, passage in enumerate(ranking, 1):
                key = (passage.opportunity_id, passage.ordinal)
                by_key[key] = passage
                scores[key] = scores.get(key, 0) + 1 / (_RRF_CONSTANT + position)
        order = sorted(scores, key=lambda key: (-scores[key], key))
        candidates = [
            by_key[key].model_copy(update={"score": scores[key]}) for key in order
        ]
    counts: Counter = Counter()
    selected = []
    for passage in candidates:
        if counts[passage.opportunity_id] >= 2:
            continue
        selected.append(passage)
        counts[passage.opportunity_id] += 1
        if len(selected) == limit:
            break
    return tuple(selected)


def retrieve(
    engine: Engine,
    query: str,
    *,
    filters: Filters | None = None,
    method: RetrievalMethod = RetrievalMethod.KEYWORD,
    embedder: Embedder | None = None,
    limit: int = 12,
) -> Retrieval:
    query = query.strip()
    if not 2 <= len(query) <= 500 or not 1 <= limit <= 50:
        raise ValueError("Use a query of 2–500 characters and a result limit of 1–50.")
    method = RetrievalMethod(method)
    if method != RetrievalMethod.KEYWORD and embedder is None:
        raise ValueError("Semantic and hybrid retrieval require an embedder.")
    rows = catalogue(engine, filters or Filters())
    active = [row["id"] for row in rows]
    lexical, semantic = [], []

    with Session(engine) as session:
        scope = (
            select(GrowthChunk, OpportunityRow.company_id)
            .join(
                OpportunityRow,
                GrowthChunk.opportunity_id == OpportunityRow.id,
            )
            .where(
                OpportunityRow.id.in_(active),
                OpportunityRow.status == "active",
                OpportunityRow.last_seen_at == GrowthChunk.observed_at,
                OpportunityRow.canonical_source_url == GrowthChunk.source_url,
                exists(
                    select(1)
                    .select_from(OpportunitySourceRow)
                    .where(
                        OpportunitySourceRow.opportunity_id
                        == GrowthChunk.opportunity_id,
                        OpportunitySourceRow.source_url == GrowthChunk.source_url,
                        visible_source(indexing=True),
                    )
                ),
            )
        )
        scoped = scope.with_only_columns(
            GrowthChunk.opportunity_id, GrowthChunk.embedding_model
        ).distinct()
        status = session.execute(scoped).all()
        indexed = {row.opportunity_id for row in status}
        embedded = {
            row.opportunity_id
            for row in status
            if row.embedding_model
            and (embedder is None or row.embedding_model == embedder.key)
        }
        if not indexed and any((row["description"] or "").strip() for row in rows):
            raise ValueError(
                "No current indexed passages match this scope. Run grow index."
            )
        if indexed and method != RetrievalMethod.KEYWORD and not embedded:
            raise ValueError(
                "No matching passage embeddings. Run grow index --semantic."
            )
        metadata = {row["id"]: row for row in rows}
        pool = min(limit * 4, 150)
        if method != RetrievalMethod.SEMANTIC and (
            terms := " | ".join(topical_terms(query))
        ):
            text_query = func.to_tsquery(_ENGLISH, terms)
            score = func.ts_rank_cd(GrowthChunk.search_vector, text_query)
            sql = (
                scope.with_only_columns(GrowthChunk, score)
                .where(
                    GrowthChunk.search_vector.op("@@")(text_query),
                )
                .order_by(score.desc(), GrowthChunk.opportunity_id, GrowthChunk.ordinal)
                .limit(pool)
            )
            lexical = [
                _passage(row, metadata[row.opportunity_id], float(value))
                for row, value in session.execute(sql)
            ]
        if method != RetrievalMethod.KEYWORD and embedded:
            vector = _encode(embedder, [query])[0]
            distance = GrowthChunk.embedding.cosine_distance(vector)
            sql = (
                scope.with_only_columns(GrowthChunk, distance)
                .where(
                    GrowthChunk.embedding_model == embedder.key,
                    GrowthChunk.embedding.is_not(None),
                )
                .order_by(distance, GrowthChunk.opportunity_id, GrowthChunk.ordinal)
                .limit(pool)
            )
            semantic = [
                _passage(row, metadata[row.opportunity_id], 1 - float(value))
                for row, value in session.execute(sql)
            ]

    return Retrieval(
        method=method,
        passages=_ranked_passages(lexical, semantic, method, limit),
        indexed_opportunities=len(indexed),
        embedded_opportunities=len(embedded),
        available_opportunities=len(active),
    )
