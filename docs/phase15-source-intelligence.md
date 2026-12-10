# Phase 15 source intelligence

This phase adds a permission-controlled expansion path for the existing NextWork catalogue. The first registry evaluation is deliberately small. See the [provider matrix](source-provider-matrix.md), [permission policy](source-permission-policy.md), and [recorded evaluation](../evaluation/phase15-coverage-report.json).

## How the pipeline works

1. **Seed.** An operator supplies employer identity, official domain, expected disciplines, and evidence of permitted page inspection. JSON input works for reviewed manual lists, customer-provided directories and permitted exports from search or startup providers. The application does not run its own search-engine scraper. A reviewed employer-to-ATS link can also be recorded offline.
2. **Discover.** The parser reads links and iframe sources from a bounded set of employer pages. The existing pinned HTTPS transport checks the domain and every redirect, rejects private or non-global addresses, and limits DNS, time and response size. The parser accepts only explicit supported ATS hosts and slugs. It records ambiguous ownership for review instead of assigning a board by employer name similarity.
3. **Verify.** The existing Greenhouse, Lever and Ashby adapters check the documented endpoint and parse a first response page under an explicit validation scope. An empty page reports an inconclusive check because an empty board and an unknown tenant can both produce zero results. API response shape and an employer-origin link are different evidence. An ATS-only result remains a research lead when the employer connection is unresolved.
4. **Authorize.** The Source administration workspace at `/app/source-admin` shows candidates, links, validation, decisions, recent ingestion and coverage. A server allowlist binds operator access to authenticated UUIDs. Configuration and evidence are not permission. An operator records the written terms and separately chooses the permitted fields and uses.
5. **Collect and load.** The importer checks authorization before networking and again in the write transaction. A minimum refresh interval reserves a board refresh slot under an advisory lock. Async collection caps work at four boards and paces providers within a collection process. Retryable failures get bounded exponential backoff. Long `Retry-After` and repeated transient failures open a provider cooldown in the client. Lever uses bounded offset pagination. The client discards raw managed responses after normalization. Partial reads do not advance missing counters.
6. **Read and remove.** Search exposes only currently authorized, retained attributions in the participant stack. REST, MCP and recommendation services share the underlying catalogue query. Local retrieval and indexing also require their own description scope. A grant change strips that source’s attributions and derivatives and recomputes surviving canonical records. Celery integration reuses slot leases for discovery, board validation, authorized ingestion, freshness, coverage and retention cleanup.
7. **Measure.** Coverage uses date-bounded ingestion aggregates and catalogue attribution counts. A null rate means its denominator was zero. Verified boards, effective permissions, observed payloads, and unique jobs count different things. The coverage report never estimates the whole Indian job market.

The migration reuses `companies`, `sources`, `source_boards`, `ingestion_runs`, `ingestion_errors` and `opportunity_sources`. It adds candidate and permission tables, validation/decision events, coverage snapshots, and a nullable retention cutoff. Existing pending/legacy data remains in PostgreSQL and is filtered in the strict participant profile. See [Architecture](architecture.md).

## India-specific normalization

The location filter retains multiple cities, adds Kolkata and Ahmedabad, and still requires explicit evidence for remote India. Positive minimum experience overrides broad entry-level language. The category is stored independently of career stage, with a distinction between confirmed paid, explicitly unpaid and unspecified internships. ATS descriptions can supply explicitly stated graduation years, labeled durations, ISO-dated deadlines and INR amounts with a source-stated pay cadence. Unclear amounts and periods remain unknown. Degree requirements retain the source text rather than guessing equivalence.

A programme call uses `ProgramIntake` for organizer, eligibility, deadline, duration, stages and original application link. This model separates hackathons, competitions and similar programmes from compensation-based ATS job records. This phase does not import separate event or research feeds into that model. The discovery UI can filter approved ATS postings categorized as research internships or hackathons. Candidates for a standalone organizer feed are documented in the matrix.

Deduplication requires the company identity plus an unambiguous original URL or an exact, substantial match across description, normalized location, employment type and observation windows. The second path only uses description when the source permits processing. An identical title alone is insufficient. Every accepted duplicate keeps its own attribution and freshness record.

## Reproduce locally

From the repository root with a PostgreSQL URL in `NEXTMOVE_DATABASE_URL`:

```sh
export NEXTMOVE_SOURCE_POLICY_REQUIRED=true
uv run --locked nextmove db migrate
uv run --locked nextmove sources record-evidence evaluation/phase15/razorpay-reviewed-link.json
uv run --locked nextmove sources list
uv run --locked nextmove sources coverage
uv run --locked nextmove db import
```

The bundled Razorpay evidence does not authorize an API request or catalogue import. When you have written scopes, record a seed containing `key`, `employer`, `official_url`, `career_urls`, `identity_reference`, `inspection_reference` and `board_validation_permitted`. Only then use `nextmove sources discover reviewed-employers.json` and `nextmove sources validate BOARD_KEY`. Review the decision in the Source administration workspace. When commercial display, the base bundle and retention are explicitly approved, `nextmove db import` can fetch the registered board in strict mode.

Use `NEXTMOVE_SOURCE_OPERATOR_IDS` for the operator allowlist and `NEXTMOVE_AUTOMATION_CATALOG_ENABLED=true` for periodic source workflows. Scheduled page discovery also requires setting `NEXTMOVE_SOURCE_SEEDS_FILE` to a reviewed JSON directory accessible to the worker, for example by mounting it read-only in a private Compose override. Retention maintenance runs hourly under the strict policy even when polling is disabled. CLI cleanup is available with `nextmove sources purge`. No external credential or grant is included.

Run tests against disposable PostgreSQL with pgvector. Set both `NEXTMOVE_TEST_DATABASE_URL` and `NEXTMOVE_DATABASE_URL` to that test database, and `NEXTMOVE_TEST_REDIS_URL` to a disposable Redis broker for the worker-delivery test. Source and browser fixtures use synthetic payloads or the recorded link. Tests do not collect real postings.

```sh
uv run --locked ruff check src tests
uv run --locked pytest -q
cd apps/web
pnpm lint
pnpm test
pnpm typecheck
pnpm exec playwright test site.spec.ts
```

## Status and limits

- The research pass produced 12 employer leads, four ATS board leads, and one employer-linked board recorded offline. Three of the four leads are legacy bundled boards. The 100-board discovery target and 1,000 unique India-opportunity target remain unmet.
- No live technical board validation, authorized listing volume or real duplicate/failure rate was measured. The reproduced strict catalogue has zero authorized source boards. Test fixtures exercise the three established ATS integrations without implying marketplace coverage.
- No new external API or event feed shipped. Written pilot terms remain necessary for commercial use. A reasonable expansion is to approve the link-only field bundle with the first owner, then use an approved startup directory and a scoped India partner API to widen the sample. Report unique matches after deduplication before onboarding more sources.
- Scope validation is exact-domain and exact-ATS-host based. It does not execute career-site JavaScript, infer tenant IDs from company names, visit arbitrary search results, or bridge companies on name similarity. Unresolved ownership needs manual evidence.
- The provider cooldown runs within a batch. Cross-process protection comes from Celery’s catalogue lease and the database board refresh floor; there is no distributed token bucket for several independent collector deployments.
- Expiry enforcement applies to managed catalogue records. Public availability still uses complete-board absence, and historical application records, old backups and previously exported files have their own retention. A review of historical derivatives and release-image security remains necessary before participant onboarding.

## Completion follow-up

Migration `0011` adds an independent PostgreSQL programme catalogue for reviewed organizer announcements. Operators record organizer identity, attach a separate written decision and upload approved JSON batches. The server issues no requests to the supplied URLs. Every item keeps its own official notice URL, original application link, organizer, category, India-location evidence, observation and retention timestamps. Eligibility, programme schedule and application stages require their own checked fields. The participant programme view excludes expired, unlicensed, revoked and explicitly closed calls. Approved source records appear in Source administration and live programme counts are separate from ATS metrics.

Reviewed JSON and CSV seed exports now support source provenance, written reuse references and deterministic priority for explicitly Indian metros/remote eligibility and the relevant disciplines. Use the following offline command before discovery.

```sh
uv run --locked nextmove sources seed-plan reviewed-employers.csv
```

CSV uses the same field names as `EmployerSeed`. Separate multiple locations, career URLs, disciplines and categories with `|`. Use `seed_origin` and `reuse_reference` when the data originates in a third-party directory or search export. Keep actual customer or provider exports in a private mounted location.

For a programme, record the organizer in Source administration, enter its written grant, then paste a batch into **Import approved programme announcements**. The fields accepted by `POST /v1/source-admin/programme-sources/{key}/intake` are defined by `ProgrammeBatch` in OpenAPI. Each record needs `external_id`, `title`, `organizer`, `category`, `source_url`, `application_url`, and `observed_at`. Add `locations` with `name` and optional `country`, a `work_mode`, and approved optional facts. Programme observations are append/update intake. A missing entry in a partial upload does not declare a listed programme closed.

Run the synthetic capacity test against disposable PostgreSQL with `NEXTMOVE_TEST_DATABASE_URL` set.

```sh
uv run --locked python evaluation/phase15/benchmark_capacity.py
```

This benchmark uses fabricated identities expressly labelled as fixtures and mocked provider responses. It cannot establish employer coverage or permission. No new external connectors were activated. [Exact approval packet](phase15-approvals.md)
