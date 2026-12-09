# Architecture decisions

## ADR 001 — Start with a modular monolith

**Status** Accepted.

**Decision** Package NextWork AI as one Python application and add internal modules as their responsibilities become concrete.

**Rationale** Early product boundaries may shift as we learn how discovery, evidence, and recommendations fit together. Local Python calls keep those boundaries inexpensive to change. Every module shares a release, so keeping imports and responsibilities focused matters as the project grows.

## ADR 002 — Use Python 3.12 for Phase 0

**Status** Accepted.

**Decision** Use the Python 3.12 minor series for development and declare that same compatibility range in package metadata. Let uv install a native Apple Silicon build and select the patch release.

**Rationale** Python 3.12 follows the requested baseline and supports the standard-library and typing features this project needs. It receives upstream security fixes through October 2028. The minor-series constraint keeps the declared compatibility aligned with the version exercised here and permits security patch upgrades. [Python version support](https://devguide.python.org/versions/)

## ADR 003 — Use uv and an installed `src` layout

**Status** Accepted.

**Decision** Use uv for interpreter management, environment creation, dependency resolution, and command execution. Use `uv_build` to package `src/nextmove_ai` and register the `nextmove` command. Track `uv.lock` and use `--locked` for routine setup and checks.

**Rationale** A single workflow makes setup reproducible on a fresh checkout. Installing the package makes the CLI and imports work through standard Python mechanisms. The build backend adds a build-time requirement and Phase 0 needed zero third-party runtime dependencies. [uv project files](https://docs.astral.sh/uv/concepts/projects/layout/) · [uv build backend](https://docs.astral.sh/uv/concepts/build-backend/)

## ADR 004 — Keep quality checks local and small

**Status** Accepted.

**Decision** Configure Ruff and Pytest in `pyproject.toml` and install both through the development dependency group.

**Rationale** Ruff covers linting, import ordering, and formatting with one tool. Pytest exercises the CLI paths through small assertions and captured output. Both run locally with the project interpreter and need no application services. [Ruff configuration](https://docs.astral.sh/ruff/configuration/) · [Pytest integration practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html)

## ADR 005 — Use public job-board adapters

**Status** Accepted.

**Decision** Implement Greenhouse, Lever, and Ashby adapters over one HTTPX asynchronous transport. Keep ATS response schemas separate from the common opportunity schema and its filters.

**Rationale** Each provider has its own response fields, publication conventions, and failure modes. A shared contract lets the CLI process their results uniformly while retaining provider attribution. Published job-board APIs need no application credentials and provide links back to the source.

## ADR 006 — Report positive eligibility evidence and partial coverage

**Status** Accepted.

**Decision** Use deterministic geography and career-stage rules. Keep missing fields unknown, retain valid results through source failures, and expose source-level counts and status.

**Rationale** A remote label alone gives no country eligibility. A junior title can coexist with a prior-experience requirement. Explicit location, title, and description evidence makes the classifications inspectable. The first rule set prioritizes precision and can miss phrasings it does not recognize.

## ADR 007 — Store canonical opportunities separately from source listings

**Status** Accepted.

**Decision** Store the searchable record, its source attributions, and its history in PostgreSQL. Use SQLAlchemy and Psycopg for database operations, Alembic for versioned schema changes, and Docker Compose for local PostgreSQL.

**Rationale** One opportunity can appear on several boards, so a source-specific ID or URL belongs on an attribution. The original record and check history support auditing while foreign keys and transactions keep the canonical view consistent. Phase 2 searches structured fields in PostgreSQL. Vector indexing belongs to the semantic matching phase.

## ADR 008 — Change availability only with complete board evidence

**Status** Accepted.

**Decision** Count absences only on complete validated snapshots and require two such observations before marking an attribution unavailable. Track the age of the last positive observation separately.

**Rationale** Provider outages, malformed records, and interrupted pagination give no reliable evidence that missing entries closed. Keeping the status per attribution also allows a listing to remain open on a second source.

## ADR 009 — Use deterministic extraction and retain original evidence

**Status** Accepted.

**Decision** Use pypdf for bounded text extraction, a curated vocabulary for entity recognition, and Pydantic to validate facts and profile input. Preserve excerpts, source anchors, and review decisions alongside extracted text.

**Rationale** The initial rules can be verified on labelled examples and show exactly where a claim came from. Separating evidence from the user's entered profile makes corrections auditable. Model-assisted extraction can be evaluated later against these labelled outputs and user corrections.

## ADR 010 — Require attribution before upgrading repository observations

**Status** Accepted.

**Decision** Use a caller-supplied, user-scoped GitHub credential to inspect one repository at a pinned commit. Require a supported concrete source-code call and GitHub line attribution to the authenticated account for repository project evidence.

**Rationale** Dependencies and repository language metadata describe the repository. A pinned excerpt with line attribution supplies more specific evidence of the user's recorded contribution. Provenance preserves the attribution method and its limits.

## ADR 011 — Evaluate eligibility before scoring relevance

**Status** Accepted.

**Decision** Apply the same eligibility checks to all three ranking methods. Keep explicit failures out of the ranked list. Surface uncertainty and offer strict mode.

**Rationale** High vocabulary or semantic similarity provides no evidence that a candidate meets a location, work authorization, or academic restriction. Shared gates make the ranking comparison meaningful and keep reasons visible.

## ADR 012 — Start with deterministic baselines and a local MiniLM hybrid

**Status** Accepted.

**Decision** Retain keyword and TF-IDF baselines. Use a revision-pinned English MiniLM model for optional semantic inference and cache listing vectors in pgvector.

**Rationale** The baselines are small and give a useful comparison for the added semantic cost. The local model supports CPU and Apple Metal. Caching listing vectors saves repeated model work, and exact scoring is practical at the current catalogue size. Keep the labelled evaluation data outside ingestion and profile storage.

## ADR 013 — Separate trust warnings from completeness

**Status** Accepted.

**Decision** Return deterministic evidence-bearing checks and separate trust and quality output. Rank using completeness evidence. Offer a guarded, opt-in URL probe for current destination observations.

**Rationale** A missing stipend or requirement is a quality gap. A documented payment request, inconsistent identity, or unsafe redirect gives a different type of evidence. Separate outputs preserve that distinction and support later human review and model evaluation.

## ADR 014 — Reuse local embeddings and retain a lexical retrieval path

**Status** Accepted.

**Decision** Index public opportunity passages in PostgreSQL. Use text search, exact pgvector search, and reciprocal rank fusion over a shared metadata scope. Retain original excerpt offsets and source attribution.

**Rationale** Lexical matching handles exact technology names, while embeddings find related wording. The current catalogue is small enough for exact semantic scoring. Public passage indexes keep private profile evidence in user-scoped storage.

## ADR 015 — Constrain answer generation to verifiable quotations

**Status** Accepted.

**Decision** Give answer providers a bounded public context and validate an extractive answer plan before rendering. Compute market analytics and project suggestions in deterministic code.

**Rationale** Verified quotes and explicit citations support auditing. A source can establish what a specific posting says. Claims about the wider market require broader evidence. The local composer keeps the feature available without a model credential.

## ADR 016 — Bind one local profile to a read-only MCP process

**Decision.** Use SDK FastMCP from `mcp==1.30.0` as an optional extra, with a console entry point for STDIO. Bind identity through the trusted launch environment and check it at startup. Use typed projections for the protocol payloads.

**Reason.** A local host can discover the same operations without introducing a second application layer or web server. The SDK emits structured tool schemas that clients can inspect. A fixed identity keeps model-controlled inputs focused on career queries.

**Consequence.** The local host gets access to one configured profile per process. Editing data still uses the existing application interfaces. PostgreSQL read-only transactions guard the MCP connection, including hybrid reads that would ordinarily populate an embedding cache.

## ADR 017 — Keep planning in one bounded runtime

**Decision.** Let a provider-independent reasoner extract intent, request one typed action at a time, and select observed evidence. Keep authorization, tool execution, retry policy, timing, token accounting and result assembly in the application.

**Reason.** The loop is small enough to inspect and unit-test directly. An existing MCP tool supplies each capability, and a strict allowlist limits the actions a hosted model can cause.

**Consequence.** Model selection can vary without changing job ranking or trust rules. Its observations carry only the fields required to plan. The terminal assembles findings from stored evidence and records each validated attempt in PostgreSQL.

## ADR 018 — Require permission and exact-payload approval for application automation

**Decision.** Use the pinned Playwright runtime for representative local ATS forms. Require an explicitly authorized portal before enabling browser access. Hash the preview, claim the record transactionally before submit, and verify an explicit job-specific receipt. Give real listings a manual handoff while live permission is unverified.

**Reason.** ATS recognition and a public posting establish routing and provenance. Permission to send a candidate's information is a separate decision. A resume hash and approved form values prevent stale approval from covering a materially different application.

**Consequence.** Each automated attempt has one submission opportunity. An uncertain network or confirmation outcome remains visible and blocks another automated attempt. The applicant can report a manual outcome through a separate state.

## ADR 019 — Schedule opt-in jobs and keep durable state in PostgreSQL

**Decision.** Use Celery Beat and Redis to dispatch jobs. Use PostgreSQL for owner settings, encrypted grants, workflow claims and notification records. Poll a selected Gmail label and restrict Calendar automation to an app-created private reminder calendar.

**Reason.** A queue handles delivery and retries. Durable uniqueness and ownership rules remain readable and testable in the database. The application can monitor recruitment signals without retaining message text or exposing a hosted webhook endpoint.

**Consequence.** Duplicate task delivery is expected and handled. Disabling a workflow stops subsequent claims. Revoking a grant stops further authorized access while retaining previously recorded private history. External messages and invitations would need a separately approved execution path.

## ADR 020 — Keep the REST boundary separate from service logic

**Decision.** Use versioned FastAPI routes, operator-issued opaque bearer credentials, and PostgreSQL rate counters. Call existing application services with the authenticated profile identity. Expose persisted agent progress over SSE and retain MCP on local STDIO.

**Reason.** The frontend can discover typed operations in OpenAPI while ownership, recommendations, and workflow rules stay reusable. A database-backed digest makes token expiry and revocation visible across server processes.

**Consequence.** Provisioning uses the trusted local operator. The initial HTTP supervisor is process-bound and may leave a persisted checkpoint after abrupt loss of the server process. SSE can reconnect without replaying execution.
