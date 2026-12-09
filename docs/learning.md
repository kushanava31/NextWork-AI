# Learning guide

## Git and local configuration

Git records snapshots of the source tree. `git status --short` shows what Git sees as changed or untracked. `.gitignore` keeps local environment files and generated files out of routine additions. `.env.example` is the tracked place to document variable names and non-secret examples when the application has settings.

## Python, uv, and dependencies

Python is the interpreter. A virtual environment gives this project its own interpreter entry point and installed packages. uv selects Python using `.python-version`, checks the supported range in `pyproject.toml`, and creates `.venv` during sync. `uv run` executes commands in that environment, so shell activation is optional. [uv project files](https://docs.astral.sh/uv/concepts/projects/layout/)

`pyproject.toml` is where we declare what the project needs. `uv.lock` is the resolved result and includes versions for dependencies that our tools depend on. The `--locked` flag makes uv fail if project requirements and the lockfile disagree. Intentional dependency updates should include the resulting lockfile changes. [uv project files](https://docs.astral.sh/uv/concepts/projects/layout/)

The `dev` group contains Ruff for static linting and formatting, and Pytest for exercising behavior. uv's build backend packages the project and generates the installed console script. The command itself uses `argparse` and typing helpers from Python's standard library. [uv build backend](https://docs.astral.sh/uv/concepts/build-backend/)

## Imports, checks, and module boundaries

The distribution name is `nextmove-ai`, the Python import name is `nextmove_ai`, and the shell command is `nextmove`. Read `[project.scripts]` in `pyproject.toml` alongside `src/nextmove_ai/cli.py` to see how the shell command reaches a typed Python function.

`ruff check` looks for issues such as undefined names, unused imports, and inconsistent import order. `ruff format --check` checks formatting. Pytest runs Python code and checks the result against assertions. The CLI tests use `capsys` to inspect output and verify the status, help, and error paths separately. [Ruff configuration](https://docs.astral.sh/ruff/configuration/) · [Pytest integration practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html)

Before moving forward, trace `uv run --locked nextmove` from package configuration to `main()`, then read the tests to see which behavior they protect. For the first product feature, identify the business decision, the evidence it needs, and the external I/O it depends on. That separation makes it possible to test the decision using fixed inputs and swap the external implementation later.

## Phase 1 discovery

An **HTTP request** asks a server for a resource. In [sources/base.py](../src/nextmove_ai/discovery/sources/base.py), `JsonHttpClient.get()` sends a `GET` request with `Accept: application/json`. The response has a status code, headers, and a body. A 200 indicates the request succeeded, a 429 means it was rate limited, and a 5xx indicates a server error. The client considers a retry for transient failures and reads `Retry-After` when present.

An **API endpoint** is the URL and method the service exposes for an operation. [LeverSource.endpoint()](../src/nextmove_ai/discovery/sources/lever.py) builds `GET /v0/postings/{site}` and sets query parameters. `LeverSource.pages()` increases the `skip` offset after a full page. [GreenhouseSource](../src/nextmove_ai/discovery/sources/greenhouse.py) requests descriptions using `content=true`, and [AshbySource](../src/nextmove_ai/discovery/sources/ashby.py) requests compensation when exposed.

**JSON** is the response's data format. `response.json()` converts the text into Python values such as dictionaries and lists. The provider models validate each record with Pydantic. For example, Lever's `text` becomes the opportunity title and `hostedUrl` becomes its source URL. `SourcePosting` is the common validated shape that the application can process.

**Asynchronous execution** lets other boards move forward while a request is waiting on the network. [service.py](../src/nextmove_ai/discovery/service.py) starts board collections with `asyncio.gather()`. Each task yields control while awaiting HTTP or a retry delay. A semaphore limits active boards to four. Within a Lever board, pages are fetched in order because the next offset depends on whether the previous page was full.

An **adapter** translates one interface into the one the application expects. `OpportunitySource` defines the endpoint, pages, and record-mapping methods. Greenhouse, Lever, and Ashby each implement that interface. [normalization.py](../src/nextmove_ai/discovery/normalization.py) receives the same `SourcePosting` shape from all three, so India eligibility and career-stage logic can be tested independently of network access.

Run `uv run --locked nextmove discover --company dnb --limit 1 --format json` and follow one result from its `api_url` to `source_url` and `application_url`. Then compare a fixture in [test_discovery.py](../tests/test_discovery.py) with the matching adapter. A fixture is a deliberately synthetic input that exercises the same parsing code without depending on a live listing.

## Phase 2 data engineering

**ETL** means extract, transform, and load. Extraction requests the ATS board feeds and retains the original job records. Transformation validates them with Pydantic and applies the shared company, location, employment, and career-stage rules. Loading saves canonical opportunities, their source records, and a history of checks in one transaction per board. Trace this path through [discovery/service.py](../src/nextmove_ai/discovery/service.py) and [storage/ingestion.py](../src/nextmove_ai/storage/ingestion.py).

A **relational database** represents relationships using IDs and enforces rules with keys and constraints. One company can have many opportunities, and one opportunity can have many source attributions. The foreign keys in [schema.py](../src/nextmove_ai/storage/schema.py) keep those relationships valid. A unique board and external-ID pair means repeated runs can update the same attribution consistently.

**SQLAlchemy** maps Python classes to PostgreSQL tables and builds parameterized SQL from query expressions. **Psycopg** is the driver that sends SQL to PostgreSQL and returns results. A SQLAlchemy session groups writes into a transaction. If a database operation fails mid-board, the session rolls back the board's writes. See [database.py](../src/nextmove_ai/storage/database.py) and [queries.py](../src/nextmove_ai/storage/queries.py).

A **migration** is a versioned schema change. Alembic applies the initial revision and records its ID in the database. Future schema changes will have their own migration so existing local databases can be upgraded. Run `nextmove db migrate` before importing into a fresh database.

**Duplicate detection** starts with the source's stable identity. A new attribution can join a same-company opportunity using its application link and title or strong agreeing content and location evidence. Inspect the source links and raw records with `db search --id <uuid> --include-raw` after an import. The canonical ID identifies the catalogue entry and each source ID identifies what that board published.

**Docker isolation** runs PostgreSQL in a container managed by Docker Compose while the Python CLI runs on the Mac. The container supplies a consistent server environment. It exposes a local port for SQL connections, and the Docker volume keeps the data separately from the container lifecycle. See [compose.yaml](../compose.yaml).

## Phase 3 profile intelligence

| Concept | What it does in NextWork AI |
| --- | --- |
| NLP | Natural language processing is the broader discipline. This phase uses text normalization, sentence boundaries, and contextual rules over extracted resume, research, and project text. |
| Information extraction | Converts text to particular facts and relationships. A line in an education section becomes a proposed education fact with a page and line. |
| Entity recognition | Finds a named thing in text. The vocabulary recognizes “Postgres” as PostgreSQL and uses token boundaries to separate “Java” from “JavaScript.” |
| Structured output | The result has named, validated fields, such as `Fact(field, original_value, provenance, state)` and `EvidenceView`. Pydantic checks these fields whether they came from rules or user input. |
| Skill evidence | The specific observation that supports a capability claim. An attributed `pd.read_csv(...)` call can support use of pandas. A dependency listing gives repository context. The kind, source excerpt, and review state tell the consumer what the observation supports. |

Read [profile/extraction.py](../src/nextmove_ai/profile/extraction.py) to follow PDF text into a fact candidate or evidence item. Read [profile/github.py](../src/nextmove_ai/profile/github.py) to see how parsing Python into an abstract syntax tree exposes calls and imports. Compare those outputs with the labelled examples in `tests/fixtures/profile/`. The tests verify the original excerpt remains available after user review.

## Phase 4 ranking mathematics

**TF-IDF** represents each job as a sparse vector of words and two-word phrases. Term frequency grows as `1 + log(count)` for terms that appear. Inverse document frequency is `1 + log((1 + N) / (1 + df))`, where `N` is the number of eligible documents and `df` is the number that contain the term. This reduces the influence of words common throughout the catalogue. Scikit-learn fits the vocabulary and document weights to the eligible job corpus. It transforms the profile with that same vocabulary. [Scikit-learn TF-IDF documentation](https://scikit-learn.org/stable/modules/feature_extraction.html#tfidf-term-weighting)

**Embeddings** are dense numeric representations produced by a pretrained model. MiniLM maps short English passages to 384 coordinates. The ranker averages chunk embeddings weighted by chunk length and normalizes the resulting job vector. Related wording can produce closer embeddings even when exact tokens differ. [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)

**Vector similarity** compares two such representations. Cosine similarity is the dot product divided by the product of the vectors' lengths. On unit vectors it equals the dot product. Phase 4 clips negative cosine values to zero for the hybrid factor. The TF-IDF cosine ranges from zero to one because its coordinates are nonnegative.

**Feature engineering** turns source observations into comparable numeric values. For example, required-skill coverage is the fraction of recognized required skills with accepted supporting evidence. Project evidence relevance is the fraction backed by accepted project excerpts. Preference alignment averages stated preference checks and title-token overlap. Phase 5 listing quality uses confirmed disclosures about the employer, responsibilities, eligibility, and stipend when applicable.

**Ranking** sums factor values multiplied by their configured weights, then expresses the total on a 0–100 scale. For example, a 0.8 required-skill coverage value contributes 28 points with the 0.35 weight. The result measures the defined relevance signals. Eligibility and unknowns remain separately visible. See [evaluation/README.md](../evaluation/README.md) for Precision, Recall, NDCG, latency, and memory.

## Phase 5 evidence rules

A rule translates a reproducible observation into a finding. The payment rule looks for applicant fee or deposit language together with a stated amount or a payment requirement, and handles common waivers. The compensation rule uses comparable monthly INR amounts and checks whether an exceptional amount is presented alongside promotional promises. The report retains the original excerpts so a reviewer can check the interpretation.

**Severity** describes the practical consequence of the signal. **Evidence strength** describes how directly the available source supports the finding. A missing stipend is informational. An explicit deposit request can carry higher severity and stronger evidence. A timing failure on a public page leaves availability unresolved.

A false positive is a warning on a benign labelled listing. A false negative is a missed warning on a suspicious labelled listing. The fixtures expose both errors. A classifier would need a larger independently reviewed dataset, grouped holdouts, and measured improvements in recall and reviewer workload at an acceptable false-positive rate. [Evaluation guide](../evaluation/README.md#phase-5-trust-evaluation)

## Phase 6 retrieval and career intelligence

**Retrieval-augmented generation (RAG)** fetches relevant observations at question time and supplies them to the answer composer. Here the composer can select evidence and labelled suggestions. The application validates its choices and prints source links.

**Chunking** divides a long description into smaller passages. Each one retains its offsets in the original text, so a quoted requirement is traceable. Small overlap helps keep a sentence near a boundary visible.

**Vector retrieval** embeds the question and compares it with stored passage vectors using cosine distance. **Keyword retrieval** searches normalized terms through PostgreSQL’s text index. **Hybrid retrieval** fuses the two ordered lists by adding reciprocal-rank contributions, one per retriever that returned the passage.

**Context engineering** chooses which passages the composer sees. This implementation filters by metadata first, then caps passage count, text size, and source repetition. Short, attributable excerpts make it easier to verify the answer.

**Fine-tuning** updates a model’s parameters using training examples. **Retrieval** changes the evidence supplied for each question while keeping the same pretrained parameters. Updating the index is enough for new public postings to enter this pipeline.

The market report asks a separate counting question. It shows the share of sampled postings that mention a canonical skill and displays the observation dates and source mix. The project planner uses those counts and reviewed profile evidence to select suggested milestones. [Evaluation guide](../evaluation/README.md#phase-6-retrieval-and-grounding-evaluation)

## Phase 7 Model Context Protocol

| Concept | How it applies to NextWork |
| --- | --- |
| MCP host | The AI application that manages models, user consent, connections and which returned data enters the conversation. Claude Desktop can serve as the host. |
| MCP client | The protocol component inside the host that starts NextWork, negotiates capabilities and sends requests. MCP Inspector is a separate test client. |
| MCP server | The FastMCP process that advertises and handles NextWork operations, then calls the existing application services. |
| Tool discovery | The client sends `tools/list` to get names, descriptions and schemas. It can then send `tools/call` with a name and validated arguments, such as `opportunity_id` for `get_opportunity_details`. |
| Resources | Named context that the client can fetch using `resources/read`, such as JSON at `career://skills`. |
| Prompts | Reusable message templates selected by the host or user, such as `interview_preparation`. Fetching one returns messages for the host and has no side effects. |
| JSON-RPC | The shared message format uses a method, parameters and request ID. The server uses the ID to correlate a result or error. Notifications have no request ID. |
| STDIO transport | The client launches a child process and exchanges newline-delimited JSON-RPC on its standard input and output. Diagnostics go to standard error. |
| Streamable HTTP transport | A separate process can receive JSON-RPC requests through an HTTP endpoint, with optional streaming via server-sent events. Phase 7 uses STDIO. |
| MCP and REST | REST commonly exposes domain resources through application-specific URL paths and HTTP methods. MCP defines protocol operations for capability discovery, schema-backed tool calls, resource reads and reusable prompts across transports. |
| MCP and AI agents | An agent chooses goals or actions and coordinates tasks. MCP describes how a client accesses the server's capabilities. NextWork processes each requested operation and leaves decisions to the host or user. |

Follow a tool call from the typed function in `mcp_server/server.py` into its application service, then back through a Pydantic result schema. The SDK handles protocol messages and the adapter handles profile binding and serialization. [MCP specification and transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) · [Pinned Python SDK source and documentation](https://github.com/modelcontextprotocol/python-sdk/tree/v1.30.0)

## Phase 8 agent execution loop

Open [the orchestrator](../src/nextmove_ai/agent/runtime.py) and follow the statements in order.

| Runtime line | What the statement does |
| --- | --- |
| 101 | Validates the goal length and strips surrounding whitespace before storing or sending it. |
| 102 | Retrieves the previous turn only if it belongs to the configured user and has a usable outcome. |
| 103–104 | Saves the new run and makes previously presented listing IDs available to the follow-up turn. |
| 106–111 | Requests provider approval, checkpoints the decision and ends a declined turn before calling the model. |
| 112 | Starts the wall-clock deadline for the reasoning and execution loop. |
| 113–117 | Requests a validated `Intent`, saves it and enters the loop. |
| 137–144 | Intersects the registered tool schemas with the tools actually advertised by the authorized MCP child. |
| 146–164 | Rebuilds the model context from the goal, intent, schemas, remaining tool budget and compact observations. Raw evidence is kept for the operator. |
| 165–168 | Requests one structured decision. A finish decision invokes evidence evaluation. A tool decision goes through local checks. |
| 172–186 | Checks model-call count and the token reservation, then persists the new request count before inference. |
| 187–209 | Calls the provider, accounts for usage, retries one known transient response when possible and rejects work beyond the budget. |
| 214–231 | Checks tool registration, validates arguments locally, applies the bound filters and previously observed IDs, and rejects duplicate calls. |
| 233–245 | Charges each attempt against the tool budget and records it before execution. |
| 246–253 | Executes through the existing MCP service, projects its output for human evidence and model context, and tracks usable listing IDs. |
| 254 onward | Converts errors and interrupted reads into persisted observations. A retryable read may run once more within the same budgets. The next iteration receives the resulting status. |
| `_evaluate` | Checks selected evidence against the goal. Missing required tool evidence produces a partial result. A trust-focused shortlist keeps candidates whose stored checks meet the shortlist rule. |
| `_finish` | Saves the status, evidence, reported tokens, and optional estimate, then hands the result to the terminal renderer. |

The model chooses what to investigate and which observations to present. Existing services decide what the catalogue contains, calculate ranking and trust signals, and construct evidence-based project suggestions. The terminal shows tool names, outcomes, evidence and a concise result summary. It does not request or process private reasoning blocks.

## Phase 9 browser-assisted applications

| Concept | What it does here |
| --- | --- |
| Playwright | Controls Chromium through a typed Python API. Tests use it to load real HTML, inspect form controls, attach a PDF, and observe the response after a click. |
| Browser context | A fresh browsing session owns its own cookies and storage. Preparing and submitting use separate contexts so they cannot borrow an existing login or each other's session. |
| DOM and selectors | The DOM is the browser's object tree for the page. A selector locates a specific form or a control by field name. The adapters inspect labels, types, required flags, form action and native constraints. |
| Form mapping | A table connects recognized control names to trusted profile fields, applicant answers, or the selected resume. An optional model can suggest a contact-field mapping for applicant review. It receives no field values. |
| State machine | A state records what can happen next. Only an approved preview can be claimed. Claiming it consumes the right to send, and a lost receipt leaves a durable state for manual investigation. |
| Submission verification | A click indicates that the browser attempted an action. Confirmation additionally requires a successful response, the expected job ID and a visible receipt on the permitted mock portal. |

The [service code](../src/nextmove_ai/applications/service.py) ties these steps together. The [Playwright isolation](https://playwright.dev/python/docs/browser-contexts) and [network routing](https://playwright.dev/python/docs/network) guides explain the browser APIs used.

## Phase 10 integrations and background jobs

| Concept | How NextWork uses it |
| --- | --- |
| Message queue | Redis holds pending job messages until a worker accepts them. A message identifies a workflow and schedule slot. |
| Background worker | Celery runs the work outside the interactive process. A worker claims a PostgreSQL slot before it makes provider calls or changes state. |
| Scheduled job | Beat calls the dispatcher every minute. The dispatcher derives the appropriate slot, such as the current hour for recommendations or the India calendar day for a briefing. |
| OAuth 2.0 | A user grants scoped Google access through a consent screen. A short-lived access token authorizes API calls. An encrypted refresh token lets the worker obtain later access tokens without asking for the account password. |
| Webhook | A provider can push a notification to an authenticated endpoint when data changes. The local app uses polling. Gmail push via Pub/Sub could later wake the same processing workflow. |
| Event-driven architecture | A classified email becomes a durable signal with a stable key. That signal drives a notification and can suppress a routine follow-up for a matching application. Duplicate delivery does not create a second signal. |
| Backoff and idempotency | Backoff spaces out repeated transient failures. An idempotent handler can receive the same event again without creating a second notification or calendar event. |

Read [the workflow scheduler](../src/nextmove_ai/automation/queue.py), [Gmail processing](../src/nextmove_ai/automation/mail.py), and [private Calendar reminders](../src/nextmove_ai/automation/calendar.py) to see the boundaries between delivery, interpretation and side effects.

## Phase 11 HTTP request flow

A request such as `GET /v1/documents/{id}` first crosses the body, peer-limit and logging boundary. FastAPI validates the UUID and runs the authentication dependency. The dependency checks the bearer digest and returns the user ID on that token. The route calls `profile.service.get_document(engine, user_id, document_id)`. SQLAlchemy obtains a pooled connection and issues a SELECT constrained by both identifiers. A matching record becomes a typed `DocumentView`. FastAPI serializes it to JSON and adds the request ID. A missing or foreign record enters the same error handler.

Agent SSE splits execution from delivery. A POST reserves a run and returns its ID. The local runtime records each tool attempt. The GET stream reads those records and emits events with stable IDs so a network reconnection can continue from the last step seen by the frontend. [Complete API contract](api.md)
