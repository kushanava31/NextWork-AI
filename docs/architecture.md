# NextWork AI architecture

The Phase 12 frontend sits in `apps/web`. Public routes render in Next.js, and private routes use a same-origin adapter to the authenticated FastAPI service. The service layer remains shared by REST, MCP, the CLI and background workers. [Frontend architecture](frontend-architecture.md) · [Frontend QA](frontend-qa.md)

Phase 13 verified the boundaries using disposable PostgreSQL schemas, real Redis delivery, local browser fixtures and MCP STDIO. It includes labelled evaluation for extraction, ranking, retrieval, trust and application preparation. The agent fixtures measure the runtime independently of hosted inference. [Phase 13 evaluation and security review](phase13-evaluation.md)

Phase 14 packages the frontend and Python monolith in a Compose deployment, with separate processes for one Celery worker, Beat and the migration job. PostgreSQL and Redis stay on the container network. Chromium runs as an optional disconnected fixture job. Account export uses one read-only PostgreSQL snapshot. Deletion serializes against new worker claims and agent reservations, checks active grants, and removes owned records in one transaction. Account quotas use shared PostgreSQL counters. [Deployment guide](deployment.md) · [Readiness report](deployment-readiness.md)

## Request and tool observability

The ASGI request boundary assigns its own correlation ID, returns it in `X-Request-ID`, and emits JSON events with route templates, status and elapsed time. Unexpected stream failures close the stream and record the exception type so the browser can replay from its last event ID. The REST agent runner carries the originating request ID into acceptance, tool and completion records together with the run ID. Tool metadata is limited to status, sequence, attempt and allowlisted name. Completed traces also report token counts. Owner-scoped PostgreSQL trace records retain the execution evidence served to users. Operating logs omit prompts, request bodies, tokens, profile values and raw provider errors.

OAuth refresh checks the active credential generation before network I/O and again before returning access. Rotation updates use the encrypted value read at refresh time. An invalid response for an older grant leaves a concurrently rotated grant active. Application previews validate field-type compatibility before mapping private profile values. These controls complement the existing exact-payload digest and one-submission guard.

## Application boundary

NextWork AI is a modular monolith packaged under `src/nextmove_ai`. The CLI runs discovery and database operations. The local MCP server exposes selected read operations to AI hosts. Live discovery makes public read-only requests and returns in-memory results. Phase 2 reuses that collector to persist source records and check history in PostgreSQL.

| Code | Responsibility |
| --- | --- |
| `cli.py` | Loads a directory, selects boards, passes the filters to discovery, and renders text or JSON. |
| `discovery/directory.py` and `boards.toml` | Load and validate the configured public board identifiers. The bundled directory ships with the package. |
| `discovery/sources/` | Implement ATS-specific URLs, pagination, response validation, field mapping, and optional detail retrieval. |
| `discovery/normalization.py` | Builds the common Pydantic opportunity and preserves the application URL, original posting URL, board URL, API URL, and UTC retrieval timestamp. |
| `discovery/geography.py` and `classification.py` | Apply deterministic location and career-stage rules to provider-neutral evidence. |
| `discovery/service.py` | Collects boards concurrently, preserves valid rows through partial failures, reports board status, applies filters, and calculates counts. |

## Discovery flow

1. Load the directory and create a shared HTTPX asynchronous client.
2. Fetch up to four boards concurrently. Greenhouse lists published jobs with `content=true`. Lever pages its public JSON feed with `skip` and `limit`. Ashby returns a jobs array with public compensation data where available.
3. Parse the provider payload into a common `SourcePosting`. Invalid records are reported individually. Explicitly unlisted Ashby jobs are excluded. Repeated IDs within a board are reported and counted once.
4. Normalize a validated row into an `Opportunity`. Its UUID is stable for a provider, board, and external ID. Dates use the provider's publication field when available. Lever record creation and Greenhouse update times carry different meanings and are excluded from publication dates.
5. Report counts for the selected boards before applying the result filters or display limit. Each source exposes the raw record count and the validated listing count. A later page failure retains prior results and marks the source partial.

Requests use a five-second connect timeout, a ten-second HTTPX timeout for other I/O, and a 15-second wall-clock deadline per attempt. Transport errors, HTTP 408, 429, and 5xx can retry up to three attempts in total. Retry delays respect the provider's `Retry-After` within the 15-second delay budget. A larger delay is reported as a source failure. A malformed envelope, invalid JSON, or permanent HTTP error is reported immediately.

| Provider | Directory entry and verification |
| --- | --- |
| Greenhouse | Razorpay. [Job board](https://job-boards.greenhouse.io/razorpaysoftwareprivatelimited) · [Job Board API docs](https://docs.greenhouse.io/job-board.html) |
| Lever | Dun & Bradstreet. [Job board](https://jobs.lever.co/dnb) · [Postings API docs](https://github.com/lever/postings-api#get-a-list-of-job-postings) |
| Ashby | Sarvam. [Job board](https://jobs.ashbyhq.com/sarvam) · [Job Postings API docs](https://developers.ashbyhq.com/docs/public-job-posting-api) |

## Interpretation rules

- **Location.** The city filters use aliases for Bengaluru, Hyderabad, Pune, Mumbai, Delhi NCR, and Chennai. Other Indian cities, states, and India-only records can match `other-india`. Secondary ATS locations are evaluated as well. The reported country describes the primary location when known. An India filter can match a secondary location while the primary country remains foreign.
- **Remote eligibility.** India remote matches require a remote work mode plus an India location scope or explicit language about where candidates can be based. A generic remote label or a description mentioning Indian customers is insufficient. Recognized exclusions override positive signals. This is a conservative rule set and may miss unusual phrasings.
- **Career stage.** An internship label or a clear internship title marks an internship. Strong signals for entry-level include a graduate or junior title, an apprenticeship, or a stated minimum of up to two years of experience. For non-internships, the fresher flag requires explicit new-graduate eligibility or a zero-year minimum. Senior titles and higher minimums override weaker early-career signals. A job can be entry-level and still require prior experience.
- **Evidence.** Structured salary ranges retain source currency and interval. Simple explicitly labelled salary or stipend lines are retained as text when structured pay is absent. Greenhouse detail pay retrieval is opt-in per board. Missing dates, experience, and locations remain null. Work mode, employment type, and career stage can be unknown. Published status reflects the board at retrieval time.
- **Counts.** Source counts describe successfully mapped postings at retrieval time. Treat a partial source's count as a lower bound on mapped results. The live command counts provider postings. Stored search counts canonical opportunities after deduplication.

Future capabilities can use small typed interfaces for their external dependencies. Keep ranking and eligibility rules independently testable, and preserve the evidence used for each decision.

## Phase 2 storage

Storage lives in `src/nextmove_ai/storage/`. It consumes board snapshots from the Phase 1 collector, so both modes share the same public APIs, Pydantic validation, India rules, and employment normalization.

| Table | Responsibility |
| --- | --- |
| `companies` | Canonical employer identity and display name. |
| `sources` | ATS providers. |
| `source_boards` | Verified provider, region, and board identity, linked to the employer and saved configuration. |
| `opportunities` | Canonical opportunities, searchable fields, preferred URLs, status, and freshness timestamps. |
| `opportunity_sources` | One attribution per board and external ID, with original URLs, latest raw JSON, and availability. |
| `opportunity_checks` | Seen, missing, and unavailable observations, with original JSON on initial retrieval and subsequent changes. |
| `ingestion_runs` | One run per board per invocation, including timing, status, and counts. |
| `ingestion_errors` | Fetch, record, detail, and storage errors tied to the run. Rejected records retain their raw data for diagnosis. |

Foreign keys connect the catalogue and audit rows. Unique constraints protect employer, provider, board, source listing, and per-run check identities. The database indexes deduplication keys, run history, availability and freshness, career stage, and India location arrays.

### Extraction, transformation, and load

1. Register the source, company, and board and record a running ingestion before starting HTTP requests. Fetch complete board snapshots with raw records and per-record retrieval times. HTTP work runs outside the write transaction.
2. Reuse the Phase 1 Pydantic models and rules for country, location, eligibility, and employment. Normalize company identities with Unicode compatibility normalization, case folding, and whitespace collapse. An optional matching `company_key` can tie verified aliases together. Legal suffixes remain meaningful unless the directory supplies an explicit common identity.
3. Load each board in its own transaction. PostgreSQL upserts update the source listing by board and external ID. Canonical data and the check history commit with the same transaction. SQL failures roll back the board update and record a separate failure when the database is reachable.
4. A transaction-scoped PostgreSQL advisory lock serializes catalogue writes across local processes. A finalized newer run supersedes an older run that finishes out of order. Applying an already finalized run again leaves its catalogue and checks as recorded. Repeated imports create new audit runs while preserving stable catalogue IDs.

### Matching and freshness

- An existing board and external ID always updates its attribution. New source IDs may link to a single same-company candidate with the same normalized title and application URL after dropping known tracking parameters. The saved application URLs retain the provider's original query and fragment.
- Across different ATS providers, a second rule requires an exact match on a substantial normalized description, title, location, country, employment type, and work mode. It uses only available candidates seen within seven days and rejects conflicting publication dates separated by more than seven days when both dates exist. Ambiguous candidates and conflicting IDs on the same board stay separate. The rules favor precision, so duplicates can remain when providers publish materially different descriptions or locations.
- One complete board miss records a missing observation. Two complete misses make that attribution unavailable. Partial or failed snapshots leave absent entries alone. A new positive observation resets the miss count. If another source is available, the canonical opportunity stays active and can switch to that source's application link.
- A seven-day age threshold marks stale data in search and statistics. Age alone never closes a listing. The CLI uses the public board as the source of availability evidence and does not probe individual application links.
- The preferred canonical source is an available attribution with the fewest misses, with earlier attribution registration as the tie-breaker. All original application and posting URLs remain available in attribution records.

### Local database lifecycle

`compose.yaml` uses the multi-architecture PostgreSQL 16 image with pgvector, a loopback-only published port, a health check, and a named persistent volume. Alembic migration `0001` defines the initial schema and ships inside the application wheel. SQLAlchemy opens transactions and sends PostgreSQL operations through Psycopg. The discovery package has no dependency on database sessions or SQLAlchemy.

## Phase 3 profile intelligence

The profile module exposes Python service functions in `src/nextmove_ai/profile/service.py`. The application supplying a user ID is responsible for authentication. Service reads and writes scope documents, review decisions, and skill evidence to that user. The service keeps explicit personal and academic details separate from extracted fact candidates. It never overwrites a user-entered field with PDF text.

| Table | Responsibility |
| --- | --- |
| `users` | Local profile owner identified by UUID. |
| `profiles` | Pydantic-validated personal and academic information entered by the user. |
| `career_preferences` | Target roles, locations, work modes, employment types, and notes. |
| `projects` | User-entered projects and linked GitHub repositories. |
| `documents` | Source digest, extracted text, metadata, fact candidates, and review decisions. |
| `skills` | Canonical technical names, aliases, and related skills. |
| `user_skills` | A user's associations with canonical skills. |
| `skill_evidence` | Individual claims or observations, their provenance, and the user's review state. |

Migration `0002` adds these tables to the existing database. Composite foreign keys enforce owner consistency for evidence, documents, and projects. A per-user transaction lock serializes ingestion and review writes for that profile. Exact document repeats preserve previously recorded reviews. GitHub snapshots use a stable repository identity for the project and keep evidence pinned to each observed revision.

### PDF and text extraction

pypdf validates the input and extracts searchable text under file, page, stream, and output limits. Malformed or encrypted PDFs and image-only files yield an explicit error. The application stores extracted page text, a digest of the input PDF, parser and rule versions, and selected excerpts. It keeps PDF bytes with the caller. UTF-8 research text follows the same extraction rules with line anchors.

A deterministic lexicon recognizes skill entities using aliases and token boundaries. Rules capture explicit contact labels and literal lines under education, experience, and certification headings. They store these as reviewable field/value pairs with the extracted page and line. Unknown qualifications and missing fields stay absent. Project and research text require an attestation of contribution and a concrete statement of use before they produce project or research evidence. The attestation records what the user asserted about their contribution.

### GitHub analysis

The analyzer requests the authenticated account, repository metadata, and the default branch's commit and tree from GitHub. It samples up to six README or dependency-manifest files and eight source files below 48 KiB. Every file read uses the pinned commit. Files are treated as data. The analyzer avoids symlinks and common vendored directories and reports incomplete inspection.

For supported Python modules, Python AST analysis looks for calls through imports and omits bindings it sees reassigned or shadowed. GitHub's line attribution must cover the call and identify the token's authenticated login before the service records project evidence. README mentions, dependency entries, unsupported source syntax, and use without matching attribution remain context or unavailable evidence. Line attribution identifies the recorded Git author for those lines. It provides evidence of a specific action and carries no proficiency level. [GitHub REST contents API](https://docs.github.com/en/rest/repos/contents) · [GitHub GraphQL Git objects](https://docs.github.com/en/graphql/reference/git)

### Evidence and review

| Evidence | Meaning |
| --- | --- |
| Self-reported | A manual skill declaration or an affirmative resume claim. |
| Project | Concrete usage in an attested project description or a supported code call attributed by GitHub to the authenticated account. |
| Research | Concrete usage described in a research document where the user attests to their contribution. |
| Assessment | A passing result with a stated threshold, assessor, date, and artifact reference from a trusted caller. |
| Unavailable | A mention, dependency, non-passing result, or unattributed source observation that provides insufficient evidence of personal use. |

Extraction starts in a pending state. Users can accept, reject, or correct individual facts and skill associations. Corrections retain the original value or inferred skill and quote. Changing the skill in a review produces a self-reported correction when the original observation supported another skill. Evidence types and review states remain visible to consumers. A pending observation is still awaiting user review, and acceptance records a review decision with the existing evidence type.

The profile engine uses deterministic rules with labelled fixtures. Review remains in the Python API. Phase 4 uses reviewed evidence from this service for semantic matching. Profile extraction uses deterministic rules.

## Phase 4 recommendation engine

`nextmove_ai.recommendations.service.recommend()` reads the reviewed profile and active canonical catalogue. The ranking input excludes user contact fields. Accepted project, research, and assessment evidence contributes to verified skill coverage. Accepted self-reports can appear as unverified matches. This definition of verified includes user-attested projects and research where the original evidence and attestation are retained.

1. Extract explicit required-skill mentions and formal constraints from normalized ATS fields and recognized requirements sections. The text rules identify common graduation cohorts, degree and discipline labels, numeric experience, and comparable monthly INR stipend disclosures. Desired roles are ranking preferences. Declared country, location, work mode, employment type, and stipend limits can exclude a listing when the evidence establishes a mismatch.
2. Evaluate country scope, work authorization, graduation year, mandatory qualifications, employment type, experience, location, and stipend. A known failure excludes a listing. An unresolved requirement appears as `unknown` and can be excluded in strict mode. By default, listings with established eligibility appear first. Unsupported academic, citizenship, credential, or GPA expressions are flagged for review.
3. Compute keyword coverage, TF-IDF cosine similarity, or the hybrid score. The hybrid combines required-skill coverage (35%), embedding cosine similarity (25%), project evidence coverage (15%), career preference alignment (15%), and observable listing quality (10%). These weights are experimental configuration. Required technical skills contribute to coverage, while separately identified formal qualifications go through the eligibility checks.
4. Explain each score with matching and missing normalized skills, unverified matches, reviewed project excerpts, eligibility evidence, unknown requirements, and the factor values and contributions. Scores are relevance points on a 0–100 scale. Ties use canonical opportunity IDs.

MiniLM is pinned to a model revision and runs locally via Sentence Transformers. Embedding text begins with the role title and explicit requirements, followed by the description. Long text uses up to four 224-token chunks and a length-weighted average of normalized chunk vectors. The application normalizes the aggregate vector before cosine scoring. CPU is the reproducible default, with MPS available for Apple Metal.

Alembic revision `0003` enables pgvector and adds `opportunity_embeddings`. PostgreSQL stores 384-dimensional listing vectors keyed by canonical opportunity ID and model identity. A digest of the exact input invalidates cached vectors when a posting changes. Profile vectors are ephemeral and the service never persists profile text in the vector cache. The current catalogue is small enough to score all eligible listings exactly, so the cache avoids repeated inference while ranking still considers the full eligible set. [pgvector](https://github.com/pgvector/pgvector) · [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)

## Phase 5 trust and quality

The trust module accepts a public listing and its source observations through a typed boundary. A check returns a stable identifier, category, result, provenance, evidence excerpts, severity, evidence strength, and UTC timestamp. Result states distinguish a matched observation, a warning, unavailable information, and a question that needs further verification. The assessment describes observed signals and leaves employer legitimacy open.

| Category | Rules |
| --- | --- |
| Trust | Compare employer names and career links against the curated directory. Corroborate the provider, tenant, API path, posting ID, and application link. Examine source freshness, closed status, and explicit time-zoned deadlines available in raw records. Report unsafe redirect observations, duplicate candidates, contradictory role descriptions, applicant fees, certificate-sale wording, and exceptional pay claims. |
| Quality | Check employer identification, concrete responsibilities, disclosed stipend or unpaid terms for internships, and applicant eligibility. Each applicable confirmed disclosure contributes equally to the completeness score. |

The recommendation engine runs only the network-free quality checks and exposes them as `quality_evidence`. The existing hybrid quality weight uses the fraction of applicable checks confirmed. Trust findings stay in the inspection report. Missing details affect completeness and follow-up, while trust warnings require positive evidence such as a payment request, contradictory employer identity, or observed unsafe link behavior.

ATS availability comes from Phase 2 checks. The optional live probe contributes endpoint evidence. A 404 or 410 is recorded as an endpoint warning. Timeouts and temporary errors remain unresolved and leave the stored status intact. Duplicate source records already associated with a canonical opportunity are reported as attribution. A repeated application link or substantial exact text across separate canonical IDs calls for review. The default exceptional-pay threshold is INR 250,000 per month for an internship. Promotional or guarantee language accompanying a comparable high amount triggers a warning. The threshold is configurable and has no statistical calibration.

The employer directory is keyed by ATS tenant. Razorpay and Dun & Bradstreet link from their careers pages to the corresponding ATS boards. The Sarvam entry uses an official role page that links to its Ashby posting. Recorded links are historical observations. Optional live probes distinguish a currently observed link from a curated reference. [Razorpay careers](https://razorpay.com/careers/) · [Dun & Bradstreet careers](https://www.dnb.com/en-us/about/careers.html) · [Sarvam role page](https://www.sarvam.ai/careers/jobs/de6cc1ef-2adb-4629-b100-1a78cdf4e6ea)

### Outbound request boundary

- Live checks are opt-in. Application access starts only from a corroborated employer hostname or exact ATS posting scope.
- The probe accepts credential-free HTTPS on port 443 and exact allowlisted hostnames. It validates each redirect before resolving or connecting, including the ATS tenant and posting ID on application hops.
- All returned DNS addresses must be publicly routable and outside blocked transition or special ranges. The connection is pinned to one vetted numeric address. TLS uses the original hostname for SNI and certificate validation. Requests use direct sockets with no ambient proxy or cookies.
- DNS work, socket timeouts, redirect count, URL length, and optional careers HTML reads are bounded. The probe only reads public resources and extracts static links. Redirect evidence removes query strings. [OWASP SSRF prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)

### Future supervised model

A supervised model becomes useful when reviewers have enough independently adjudicated examples of harmful and benign listings, including near misses and multilingual phrasing. Its label should describe a documented outcome or the need for manual review, with provenance and uncertainty retained. Split by employer, domain, and time to reduce repeated-template leakage. Compare with the rules on a held-out set using precision, recall, and reviewer workload. Add a model only if those measurements improve in the intended deployment context. Keep rule evidence and URL access controls independent of the model.

## Phase 6 career growth and grounded retrieval

Phase 6 uses the active canonical opportunity catalogue, reviewed profile evidence, and the existing local embedding model. Migration `0004` adds `growth_chunks`, a derived public passage index with stable document offsets, source metadata, PostgreSQL text-search vectors, and optional pgvector embeddings. Private resume text, project notes, and personal details stay outside this index. Profile analysis uses the original user-scoped profile service.

### Retrieval path

1. Chunk stored descriptions at recognizable section, paragraph, or line boundaries and retain exact character spans. Chunks have a default 850-character maximum and up to 120 characters of overlap within a long section. Embedding input includes the title, section, recognized skill aliases, and excerpt.
2. Refresh the index after an import or revalidation. Reuse an existing vector when the embedding model and input digest agree. Retrieval compares against the current active catalogue observation and excludes old indexed revisions. Updates and retired-chunk cleanup use the existing catalogue write lock.
3. Apply catalogue metadata filters before scoring. Keyword retrieval uses PostgreSQL text search on title, section, recognized vocabulary, and excerpt. Semantic retrieval uses exact pgvector cosine distance with the pinned MiniLM weights. Hybrid retrieval uses reciprocal rank fusion over lexical and semantic result positions. Report how many opportunities match the scope, have current passages, and have compatible vectors.
4. Assemble a bounded set of passages, avoid duplicate and overlapping excerpts, and retain source URL, original observation time, employer, board, and character span. Ranking allows two passages per opportunity. Answer context has a six-thousand-character excerpt budget and up to eight source IDs.

### Market cohorts and project suggestions

The market report selects titles by a documented role family or required title-word overlap. It filters active postings and defaults to the India catalogue. It counts recognized required and preferred skill mentions once per canonical listing, reports paired co-mentions, and groups numeric minimum experience when identifiable. Alternative skills may count as mentions in the same posting. Unknown requirements stay visible. Coverage counts a canonical posting for every available board that carries it, so board totals can overlap. The earliest and latest observation dates follow the cited source, and publication dates have a separate coverage count.

Personalized gaps distinguish reviewed project, research, or assessment evidence from weaker or pending claims and skills absent from the profile. A missing profile entry describes missing evidence in this application. Projects are original structured templates with milestones and ways to demonstrate completion. They prioritize covering multiple remaining gaps, weighted by required and preferred occurrence counts. Each recommendation cites the observed requirements that motivate it. Small cohorts display exploratory counts and withhold project recommendations when below the configured minimum.

### Grounding boundary

The provider-independent composer receives a question and public passages. The default composer selects verbatim excerpts locally. The optional server-side OpenAI adapter requests a structured plan with a fixed endpoint and an environment-supplied credential. Provider output may select quotes and predefined suggestion actions. Validation rejects invented source IDs, nonverbatim quotes, and advice without a corresponding fact citation. The application renders facts and suggestions separately and can abstain when evidence is insufficient. Third-party text is treated as data. Quotation validation verifies provenance and verbatim support. Broader answer relevance requires independent evaluation.

## Phase 7 personal career MCP server

`nextmove-mcp` runs the official Python MCP SDK's FastMCP adapter over local STDIO. It uses the SDK for initialization, discovery, request validation and JSON-RPC framing. Pydantic return types produce tool output schemas and structured content. The fixed resource URIs return JSON, and prompts return reusable user messages for the host to select. The adapter requires no new migration and invokes existing Python services directly.

| Surface | Delegation |
| --- | --- |
| `get_career_profile`, `get_project_evidence` | Read the selected profile through `profile.service.get_profile`. Project selection is restricted to that profile's result. |
| `search_opportunities`, `get_opportunity_details` | Use `storage.queries.search` for active filtered search or canonical ID lookup with stored source attribution. |
| `rank_opportunities` | Use the existing eligibility, evidence and ranking service. Results include factor explanations and a bounded sample of exclusions with their total count. |
| `check_opportunity_quality` | Use the stored-evidence assessment only. |
| `analyze_skill_gaps`, `get_market_skill_demand`, `recommend_projects` | Use the existing growth and market services, including source citations and cohort limitations. |
| `get_application_history` | Read the bound profile's Phase 9 application summaries, excluding synthetic fixture runs. |
| `career://profile`, `career://skills`, `career://projects`, `career://preferences` | Return typed projections of the bound profile. |
| `career://learning-plan` | Use the configured target role or the first saved target role with the growth service. Return a role-required status when neither is available. |
| `daily_career_briefing`, `opportunity_analysis`, `career_gap_review`, `interview_preparation` | Supply templates for the host to use with the relevant tools and resources. |

### Identity and permission boundary

- The local operator sets `NEXTMOVE_MCP_USER_ID` when launching the subprocess. Startup verifies that the UUID has a saved profile. A tool call has no identity selector. A project UUID can only select from the bound user's projects. STDIO assumes the launcher controls the environment and grants access to a trusted host.
- All tools advertise read-only annotations. The server also starts PostgreSQL connections with default read-only transactions and sets SQLAlchemy's PostgreSQL read-only execution option. Ingestion, profile changes and index refreshes use the existing CLI and services outside MCP. This protects the adapter against accidental database writes. It does not provision a separate PostgreSQL role.
- MCP profile payloads omit direct contact fields, raw documents, private evidence quotes and free-form preference notes. Evidence references retain review state and identifiers or source locations. Public listing details retain application URLs and source attribution. Only configured database access and local model files are used by the implemented reads. The host receives returned data and controls any onward sharing.
- Hybrid ranking uses cached embeddings where available and computes misses in memory. The MCP server disables persistent embedding writes and model downloads. Quality checks use stored observations. The server has no network listener.

## Phase 8 custom agent orchestrator

The terminal command runs one `Orchestrator`. Its `Reasoner` protocol accepts a goal or planning context and a Pydantic output type. The OpenAI adapter sends one structured request at a time with HTTPX. It passes no provider-native tools. The local runtime owns the allowlist, validation, execution, usage accounting and result assembly. Tool calls use a packaged STDIO child and the Phase 7 FastMCP read boundary.

`agent_runs` stores the owner, previous turn, goal, approved provider access, validated intent, limits, reported token usage and outcome. `agent_tool_executions` stores validated arguments, channel-safe observations and attempt timestamps. Both come from migration `0005`. A run can be inspected or used as context by the same profile. Follow-up turns select a prior run and receive its goal, intent and up to 12 selected listing IDs. Checkpoints survive process failure. Abruptly interrupted rows may retain a running status and are available for diagnosis. Follow-ups start a new bounded turn.

The operator selects the profile in the launch environment. The terminal verifies the saved profile and obtains approval before hosted inference. The child inherits that profile UUID and its database configuration, and uses PostgreSQL read-only transactions. The agent writes only its orchestration records through a separate application connection. The model can select from the intersection of the local registry and read-only advertised MCP tools. It cannot supply a different user, a process command, a filesystem path or an arbitrary URL for a tool to execute.

External job descriptions and private profile text remain in application evidence and are excluded from planning context. The planner receives allowlisted tool schemas, structured intent, tool statuses, observed UUIDs, bounded counts and normalized skill keys. Local validation checks each invocation, pins explicit Indian geography and stage filters, limits ranking to previously observed IDs, and rejects repeat invocations. For trust-related requests the shortlist requires a selected stored check with no risk warning for that listing. The underlying trust caveats and warning reports remain visible.

Budgets apply to accepted and rejected actions, including retries. The wall-clock execution timer starts after approval and covers reasoning and tool execution. MCP startup and short PostgreSQL checkpoints have separate timeouts. The provider receives a 600-token output cap per request. The runtime reserves a conservative estimate for input, schema, framing and output before sending a request. It reconciles its ledger from reported input and output totals and stops if accounting is incomplete or the budget is exceeded. The input reservation is a proxy because exact provider-side tokenization and framing are model-specific. An interrupted hosted request can have unknown billing. Optional cost estimates multiply observed token counts by operator-supplied rates and do not account for provider discounts.

Transient rate limits and explicitly retryable read errors may get one retry. Invalid tools and arguments become structured observations for the next planning decision. The final renderer evaluates required evidence against the extracted intent and uses validated evidence references. It can report partial findings, an empty cohort or an unavailable project suggestion. Source data and timestamps stay attached to facts. [Responses API reference](https://developers.openai.com/api/reference/resources/responses/methods/create)

## Phase 9 assisted applications

### Supported scope and permission

A stored HTTPS destination is classified only when the ATS host and posting path agree with an available, attributable board record. Greenhouse documents a Job Board API POST authenticated with the employer's job-board API key. Lever documents a POST key generated by an employer Super Admin. Ashby documents the employer-side `candidatesWrite` permission. These API paths do not establish permission for NextWork to automate applicant-facing browser forms. No employer-specific live permission was verified for this checkout. Real opportunities use local preparation and manual handoff. The automated path accepts only an explicitly supplied IPv4 loopback fixture capability. [Greenhouse application API](https://docs.greenhouse.io/job-board.html#submit-an-application) · [Greenhouse user agreement](https://my.greenhouse.io/users/agreement) · [Lever Postings API](https://github.com/Lever/postings-api#apply-to-a-job-posting) · [Ashby application API](https://developers.ashbyhq.com/reference/applicationformsubmit)

### Browser and data flow

1. `prepare_application()` reads the active stored posting and the owner-scoped profile. It checks the selected resume's document type, ownership and SHA-256 against the original PDF. It uses applicant-entered contact data and only accepted project evidence for the optional role-specific draft. Unsupported required declarations, missing facts, challenges and unsupported controls pause the workflow.
2. For the fixture lane, Playwright creates a fresh sandboxed Chromium context with scripts, service workers and downloads disabled. The router permits only the exact fixture form navigation and the gated submit navigation. It blocks redirects and WebSockets. Greenhouse, Lever and Ashby adapters use deterministic selectors and field mappings over representative local forms. Native browser constraints are checked on the prepared values.
3. Preview bytes are canonical JSON covering the destination, job, employer, controls, values and selected document identity and digest. `approve_application()` compares the applicant-reviewed digest with the current stored preview under a PostgreSQL lock. `submit_application()` reopens the form in a fresh context and rechecks posting identity, file bytes, controls and values. Drift invalidates approval and pauses the run.
4. A transaction claims the approved record before the browser may POST. The router checks actual multipart text and file bytes against the approved preview, forwards at most one request and performs no retry. Success requires an HTTP success response plus a visible confirmation containing the expected job ID and valid receipt marker. Missing or mismatched confirmation becomes `unknown`.
5. Optional `suggest_field_mapping()` requires consent and a paused fixture preview. It sends only a narrowly allowed ambiguous contact label, input type and allowed categories to a provider-independent reasoner. It returns a suggestion without applicant data or form changes. A caller can explicitly review a permitted mapping and prepare a fresh preview.

### State and history

`applications` has unique keys per owner and mode for both the canonical opportunity and the recognizable ATS posting. `application_events` records state changes and digests. Usable fixture drafts move from `preview` to `approved`, then `submitting` and either `submitted` or `unknown`. `paused` requires fresh review. A crash after claiming a submission can leave `submitting` durable. That status blocks further attempts and needs manual investigation, as does `unknown`.

A real application starts as `manual`. The applicant can explicitly record that they applied, yielding `reported`, with receipt verification left unset. Previews retain selected text and document metadata in the local database. Resume bytes stay in memory for the request. MCP exposes owner-scoped history summaries without form answers, document bytes or fixture entries. Preparation, interpretation, approval and submission are callable from the Python service layer. [Playwright browser contexts](https://playwright.dev/python/docs/browser-contexts)

## Phase 10 integrations and background automation

Redis carries JSON job references between Celery Beat and workers. PostgreSQL owns connection state, enabled workflows, run status and leases, notification uniqueness, Gmail signal deduplication, and the latest recommendation snapshot. The queue receives only workflow names, profile or catalogue scope, and schedule slots.

| Workflow | Default schedule and result |
| --- | --- |
| Discovery | Every 6 hours when catalogue automation is enabled. Reuses the supported public job-board collectors. |
| Freshness | Every 4 hours when catalogue automation is enabled. Revalidates tracked sources through the existing ingestion service. |
| Recommendations | Hourly with personal opt-in. Stores the top capped keyword-ranked India opportunities with eligibility and sources. |
| Gmail | Every 15 minutes with personal opt-in and a live grant. Reads label-scoped subject metadata and stores possible recruitment signals. |
| Follow-ups | Hourly with personal opt-in. Creates one local reminder after seven days for each applicant-reported application without a linked interview, rejection or offer signal. |
| Calendar | Every 15 minutes with personal opt-in, explicit calendar setup and a live grant. Adds eligible future private reminders to the app-created calendar. |
| Briefing | Once per India calendar day, after 08:00. Stores a local digest using the latest available recommendation snapshot and recent notification categories. |

### OAuth and Gmail data handling

The local operator verifies the selected profile before initiating Desktop OAuth. The one-shot IPv4 loopback callback checks state and the callback path. PKCE binds code exchange to the process that started it. The fixed Google UserInfo endpoint supplies the account subject. Gmail and Calendar use separate OAuth clients and offline grants. A Fernet key from the local environment encrypts the refresh token with an owner, account, client and connection-generation binding. Access tokens are used in memory. Revocation clears the local secret before trying Google, and an invalid grant marks the integration revoked.

Gmail uses `gmail.readonly` because its bounded time search uses the `q` parameter, which Google disallows with the narrower `gmail.metadata` scope. The implementation fetches only the subject header plus message ID, labels and receive timestamp. It never requests bodies or attachments. A dedicated user label, bounded seven-day catch-up, page cursor and one-hour overlap limit and recover collection. Unclassified metadata is transient. Persisted signals contain the classification, timestamp, optional application link and message provenance. The classifier links only a uniquely matching applicant-reported record for the same owner when both employer and role appear in the subject. A signal is a review cue and leaves the original application record intact. Incoming content cannot cause email sends or invitations. [Gmail list query and scopes](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list) · [Gmail metadata retrieval](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get)

Calendar uses `calendar.app.created`. An explicit operator action creates the secondary calendar and saves its ID. Reminder event IDs are derived from durable notification keys. A repeated insert can reconcile via an event lookup with the matching private marker. Reminder events are private and contain no attendees, and the request disables guest updates. GitHub stays on the existing repository-specific read path with a user-supplied token. [Calendar scopes](https://developers.google.com/workspace/calendar/api/auth) · [Calendar event insertion](https://developers.google.com/workspace/calendar/api/v3/reference/events/insert) · [GitHub REST authentication](https://docs.github.com/en/rest/authentication/authenticating-to-the-rest-api)

### Scheduling, failures and monitoring

Beat dispatches current slots every minute. Workers recheck opt-in and active connection state before claiming slots. PostgreSQL advisory locks prevent overlapping work for the same profile and workflow, and share one lock for discovery and freshness. The run ledger records attempts, leases, results and safe error codes. Retryable failures back off with up to four attempts per slot. Workers can recover expired leases. Partial catalogue runs preserve successful board results and surface failed boards. Recovery does not immediately re-run those successful boards.

Check `nextmove automation status` and the Celery worker logs for failures. `celery inspect ping` can verify worker liveness and `redis-cli ping` can verify broker reachability. The implementation polls Google through authorized API requests. A later deployment could accept authenticated Gmail Pub/Sub notification webhooks as wake-up signals and feed the same owner-scoped, idempotent handlers. n8n could optionally replace the scheduling and connector transport around approved workflows. Authorization, data minimization, deduplication and approval still belong at the application boundary. [Celery Beat scheduling](https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html) · [Gmail push notifications](https://developers.google.com/workspace/gmail/api/guides/push)

## Phase 11 authenticated REST backend

FastAPI is a protocol adapter beside the existing CLI and local MCP server. The HTTP lifespan creates and disposes a SQLAlchemy engine. Dependencies inject that engine and the authenticated principal. Existing application-service functions own SQLAlchemy sessions, transaction boundaries and data queries. The HTTP boundary adds input validation, response schemas, status mapping, request limits and sanitized request logging.

An incoming request receives an ID and a shared PostgreSQL peer limit. The request body is bounded before parsing. The authentication dependency resolves an opaque bearer token digest to an unexpired owner and checks that owner's request limit. The route passes that UUID and validated input to the same profile, opportunities, recommendation, trust, growth, application, agent or automation service used by other adapters. The service opens its SQLAlchemy session and executes parameterized SQL against PostgreSQL. The route serializes a typed result. For private resources, ownership is constrained in the database query and unauthorized IDs return the same 404 as missing IDs.

Agent requests reserve a durable owned run before returning 202. A turn that asks for hosted inference also requires explicit provider consent. A supervised task reuses the orchestrator with profile-bound MCP STDIO tools. SSE reads the stored, observable steps and replays them with a cursor. Public catalogue retrieval returns evidence and citations, while profile content and agent runs retain owner boundaries. Browser HTTP clients use bearer headers and explicitly configured CORS origins. [FastAPI OpenAPI security](https://fastapi.tiangolo.com/tutorial/security/first-steps/) · [FastAPI SSE](https://fastapi.tiangolo.com/tutorial/server-sent-events/)

## Phase 15 — permission-controlled source registry

Opportunity source intelligence sits between an operator-reviewed employer directory and the existing ATS adapters. A candidate records a link on a verified employer domain. Validation can observe the documented endpoint only within its inspection scope. Technical validation and the time-limited permission decision are independent. The production Compose stack requires explicit commercial scope before importing or serving a board.

The registry reuses company, provider, board and ingestion IDs. Migration `0010` stores discovery evidence, permission and validation history, coverage snapshots and an attribution retention deadline. The importer projects allowed fields before persistence and does not retain managed raw bodies. A transactional removal updates catalogue attribution and invalidates derived caches. Participant search, retrieval and indexing check current permission and retention. Celery reuses the existing workflow leases and separates refresh activity from operator authority. User-entered application history has its own lifecycle.

[Implementation and reproduction](phase15-source-intelligence.md) · [Provider evidence](source-provider-matrix.md) · [Permission policy](source-permission-policy.md)

The Phase 15 follow-up adds migration `0011`, an organizer programme table separate from ATS jobs, and authenticated programme reads. Operator-reviewed JSON batches pass the same written-grant, rate and retention boundary. Optional programme fields are projected before storage. Programme review, ingestion and revocation reuse source decision events. Reviewed JSON/CSV seed exports now have deterministic India/discipline ranking. The restore quarantine procedure invalidates restored bearer tokens and holds copied grants pending explicit reconciliation.

## Phase 16 — Bounded career workflows

The terminal and workspace default to deterministic workflows on existing services. Profile-bound MCP discovers read-only tools and keeps the deployment source policy across process boundaries. The runtime persists an owner-scoped checkpoint and records tool attempts separately from observable model request events. Migration `0012` adds the model event column to existing runs with an empty JSON array default. A cancelled or failed run can seed a new bounded turn using eligible IDs. It cannot reissue an old tool call automatically.

A configured hosted reasoner produces validated decisions through the existing provider interface. The runtime checks per-turn consent, model requests, tool attempts, duration, tokens and the configured spend estimate. It compacts observations before they can enter a provider request. The app assembles answers from tools, with the browser streaming observable events through SSE. Read-only application drafts and interview previews reuse profile and application services.

The private-beta source-controlled environment keeps hosted reasoning off. Synthetic validation, provider coverage, outstanding risks and reproduction commands are recorded separately. [Phase 16 validation](phase16-agent-validation.md) · [Provider architecture](model-provider-architecture.md)

## Phase 17 — Evidence-based career intelligence

A shared requirement parser distinguishes required, preferred and incidental skill mentions. The curated taxonomy and existing PostgreSQL profile rows produce a provenance-preserving evidence view. Feedback is kept in owner-scoped PostgreSQL rows and explicit irrelevance can exclude listings from the owner's recommendation stream. Market distributions and project suggestions use the permitted role sample. The existing default ranker remains available while the semantic and evidence methods have synthetic benchmarks only. [Phase 17 results and methodology](phase17-career-intelligence.md)

## Phase 18 — Account-driven career workspace

Email verification binds the invite to an inbox. The app stores one-use challenge digests and issues an existing database-backed session after verification. Account preferences, calendar entries and private drafts share an owner-scoped resource store with a validated schema per resource. Application previews link the selected résumé document to its source digest. Google browser connections use owner-bound state and PKCE, and participant connections remain operator-gated.

The workspace displays source-controlled opportunity categories and provenance. Local scheduling covers enabled briefing and reminder tasks. App calendars and manual drafts are separate from approved external operations. [Phase 18 feature and verification matrix](phase18-product-functionality.md)

## Phase 19 production boundaries

The staging stack separates ingress, app traffic and data traffic. An isolated PDF worker processes bounded documents over a private Unix socket. PostgreSQL owns account erasure markers and workflow leases. Restored copies remain offline while account erasures and access revocations are replayed. Release gates bind readiness to tested images, permission decisions and verified recovery. [Security architecture](security-architecture.md) · [Phase 19 engineering report](phase19-production-engineering.md) · [Release gates](release-gates.md)

## Phase 20 beta research

The existing email challenge flow now supports operator-managed cohort invitations. Beta research records live alongside account data with ownership-based export and cascading deletion. Optional product activity is recorded after affirmative consent and discarded during restore to honor possible post-snapshot withdrawal. The operator dashboard exposes aggregate study and operational state and a separate limited report queue. [Research architecture and thresholds](product-metrics.md) · [Enrollment runbook](phase20-beta-validation.md)
