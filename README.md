# NextWork AI

The public brand and distribution name are NextWork AI and `nextwork-ai`. The `nextwork` and `nextwork-mcp` commands use the existing Python module, database, environment variables and session format. Existing `nextmove` commands still work.

NextWork AI is a personal career intelligence project for engineering students, fresh graduates, and early-career professionals in India. NextWork AI discovers and stores public job postings from Greenhouse, Lever, and Ashby. Its Python profile service organizes user-entered information, documents, and skill evidence in PostgreSQL.

## Open the NextWork workspace

For the full containerized stack, start with the [private beta deployment guide](docs/deployment.md). The [readiness report](docs/deployment-readiness.md) records the local verification and release gates.

Start PostgreSQL, apply the migrations and [start FastAPI](#start-the-authenticated-rest-api) on port 8000. Use a standalone Node.js 24 installation and pnpm 11.25.0 for the web application. The following commands run from the repository root in a separate terminal. Initialize `.env.local` once per checkout and keep its key private.

```sh
cd apps/web
cp -n .env.example .env.local
openssl rand -base64 32
# Paste the output into NEXTMOVE_WEB_SESSION_KEY in .env.local.
pnpm install --frozen-lockfile
pnpm dev --hostname 127.0.0.1
```

Open [the public website](http://127.0.0.1:3000/) or [sign in](http://127.0.0.1:3000/login). The public pages can be viewed independently. For the private workspace, an operator issues a token for an existing profile in a trusted terminal at the repository root. If you are starting with an empty database, create your first profile with the optional command below. Enter the issued token on the local sign-in page.

```sh
# First run only, if you have no profile yet.
PROFILE_UUID="$(uv run --locked --extra api --env-file .env python -c 'from nextmove_ai.profile.service import create_user; from nextmove_ai.storage.database import open_database; print(create_user(open_database()))')"

# Use the UUID for your own profile and choose a suitable lifetime.
uv run --locked --extra api --env-file .env python -m nextmove_ai.api.tokens "$PROFILE_UUID" --hours 24
```

For production-mode local preview, stop the dev server and run `pnpm build` followed by `pnpm start --hostname 127.0.0.1` in `apps/web`. See the [frontend architecture](docs/frontend-architecture.md), [sitemap](docs/sitemap.md), and [QA and performance report](docs/frontend-qa.md) for verified workflows and feature boundaries.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) if needed. Open Terminal in the project directory and run the following commands. Discovery uses public APIs and requires no credentials.

```sh
uv python install 3.12
uv sync --locked
uv run --locked nextmove boards
uv run --locked nextmove discover
```

Discovery defaults to India and reports counts across the selected boards before filtering. The default display limit is 20. Use `--limit 0` to display all matches. Each result shows its original job page and application link.

```sh
uv run --locked nextmove discover --location bengaluru --location delhi-ncr --stage internship
uv run --locked nextmove discover --location remote-india --stage entry-level
uv run --locked nextmove discover --stage fresher
uv run --locked nextmove discover --company sarvam --query engineer
uv run --locked nextmove discover --all-locations --limit 0 --format json
uv run --locked nextmove discover --help
```

Pass a displayed UUID to `discover --id <uuid> --format json` to inspect the current listing with its source URLs, description, and classification evidence. This fetches current data, so a posting that has since closed or been removed may be absent. The `boards` command reads local configuration only.

Each source reports `ok`, `partial`, or `failed`. A partial or failed source makes the command exit with status 1 while preserving successful results and diagnostics. A healthy search with zero matches exits with status 0. Use `--format json` for structured diagnostics and counts.

## Company directory

The bundled [board directory](src/nextmove_ai/discovery/boards.toml) uses verified ATS board IDs for Razorpay, Dun & Bradstreet, and Sarvam. It is a starting set of employers with India listings. Counts apply to those boards and change over time.

Supply another TOML directory with `nextmove boards --directory path/to/boards.toml` or `nextmove discover --directory path/to/boards.toml`. Use the bundled file as a template. Verify each employer's board against its careers site or official ATS site and check the public API before adding it. For Lever EU, set `lever_eu = true`. For a Greenhouse board that publishes structured pay ranges on listing details, set `greenhouse_pay_transparency = true` to opt into one extra detail request per posting.

## Store and search opportunities locally

With Docker running, start the Apple Silicon-compatible PostgreSQL service and apply the migrations. The example settings use a loopback address and local development credentials.

```sh
test -e .env || cp .env.example .env
docker compose up -d --wait
uv run --locked --env-file .env nextmove db migrate
uv run --locked --env-file .env nextmove db import
uv run --locked --env-file .env nextmove db stats
uv run --locked --env-file .env nextmove db search --location mumbai --stage internship
uv run --locked --env-file .env nextmove db revalidate
```

If Docker Desktop is running on macOS and your shell cannot find `docker`, run `export PATH="/Applications/Docker.app/Contents/Resources/bin:$PATH"` in that Terminal session.

The live `discover` command still works without PostgreSQL. `db import` stores all listings the selected boards publish. Use `--company`, `--source`, or `--directory` to select boards. `db revalidate` refreshes tracked source listings using the saved board configuration. Run import to add newly posted opportunities.

Stored search defaults to active listings in India. Use `--status unavailable` for listings no longer carried by any of their sources, `--all-locations` for global results, and `--include-raw` to include the latest original API record for each source. `--id <uuid> --status all` looks up a specific canonical ID. The output includes the original listing and application links, source attribution, freshness, and the retrieval timestamps.

`NEXTMOVE_DATABASE_URL` also supports a PostgreSQL instance outside Docker. The URL must use the `postgresql+psycopg` driver. If port 5432 is in use, update both `NEXTMOVE_POSTGRES_PORT` and the URL in `.env`. The Docker volume persists when you stop the service with `docker compose stop`.

## Build a profile from Python

Apply the current PostgreSQL migrations first. The profile engine is a Python service API. The example below reads a user-provided file from the local machine.

```sh
uv run --locked --env-file .env nextmove db migrate
uv run --locked --env-file .env python
```

```python
from pathlib import Path

from nextmove_ai.profile.models import (
    CareerPreferences,
    FactReview,
    ProfileInfo,
    ReviewDecision,
)
from nextmove_ai.profile.service import (
    create_user,
    get_profile,
    ingest_pdf,
    review_fact,
    set_career_preferences,
)
from nextmove_ai.storage.database import open_database

engine = open_database()
user_id = create_user(engine, ProfileInfo())
print(user_id)  # Save this UUID for later calls and the recommendation CLI.
set_career_preferences(
    engine, user_id, CareerPreferences(target_roles=("Backend Engineer",))
)

path = Path("your-resume.pdf")
document = ingest_pdf(engine, user_id, path.name, path.read_bytes())

# Inspect document.facts and document.evidence before choosing what to approve.
# Replace selected_fact_id with the ID of the specific fact you reviewed.
# review_fact(engine, user_id, document.id, FactReview(
#     fact_id=selected_fact_id, decision=ReviewDecision.ACCEPTED,
# ))
profile = get_profile(engine, user_id)
engine.dispose()
```

Use `set_profile` to replace explicit personal and academic fields, `list_documents` and `get_document` to inspect extraction output, and `review_fact` or `review_evidence` to approve, correct, or reject an item. Corrections preserve the original excerpt. Use `ingest_project` for a project description and `ingest_pdf(..., kind=DocumentKind.RESEARCH)` for research PDFs. Use `ingest_research_text` for UTF-8 research text files. Project and research ingestion accept a contribution attestation to distinguish your own work from material you supplied as a reference.

For GitHub, call `ingest_github(engine, user_id, GitHubClient(client, token), RepositoryRef(owner=..., repository=...))` with an open `httpx.Client` and a GitHub user token that can read the explicitly selected repository. Pass the token from a secret store or a prompt. The service checks the token's GitHub account and stores commit-pinned excerpts, without retaining the token. Code-use attribution currently covers supported Python libraries. Other file types can supply context. Assessment results enter through `record_assessment`, a service function for trusted callers with actual scored results.

The PDF limits are 8 MiB and 40 pages. Supply a searchable PDF for scanned material. The database stores extracted text and a source digest. Review profile evidence before using it for downstream decisions.

## Rank stored opportunities

Apply migration `0003` before running Phase 4. The Compose service uses PostgreSQL 16 with pgvector and reuses the existing named volume. Use the UUID printed by the profile setup above. Add work authorization, graduation year and degree completion, experience, and hard preferences through the profile service before ranking.

```sh
docker compose up -d --wait
uv run --locked --env-file .env nextmove db migrate
printf 'Paste your profile UUID: '
read -r USER_ID
uv run --locked --env-file .env nextmove recommend "$USER_ID" --method keyword
uv run --locked --env-file .env nextmove recommend "$USER_ID" --method tfidf
uv run --locked --extra semantic --env-file .env nextmove recommend "$USER_ID" --method hybrid
```

Hybrid matching downloads the pinned MiniLM model on first use and runs inference locally. CPU is the default. Use `--device mps` for Apple Metal, `--local-files-only` after the model is cached, or `--weights path/to/weights.json` for a custom hybrid weight set. Use `--strict` to exclude listings with unresolved eligibility. The JSON output contains a score from 0 to 100, its factor contributions, and the constraints behind ranked or excluded results.

The same functionality is available as `nextmove_ai.recommendations.service.recommend(engine, user_id, ...)`. See the [evaluation guide](evaluation/README.md) for the labelled dataset, metric definitions, and reproduction commands.

## Inspect opportunity trust and quality

Use a stored opportunity UUID from `db search` or `recommend`. The offline report combines public source attribution, stored availability, employer references, and listing content. Add `--probe` to verify the approved public application URL and employer career page.

```sh
uv run --locked --env-file .env nextmove trust "$OPPORTUNITY_ID"
uv run --locked --env-file .env nextmove trust "$OPPORTUNITY_ID" --probe
```

Every check includes its source, observation time, strength, severity, explanation, and supporting evidence. Trust and completeness are separate. The recommendation engine includes the completeness checks in its explanations and uses their score for the existing hybrid quality factor. Ranking and default trust inspection can run offline.

The Python API is `nextmove_ai.trust.service.assess_stored(engine, opportunity_id, live=False)`. For pure rules over supplied evidence, use `nextmove_ai.trust.engine.assess()`. The [evaluation guide](evaluation/README.md#phase-5-trust-evaluation) includes the labelled fixtures and measured errors.

## Analyze career gaps and ask source-backed questions

Apply migration `0004` and index the stored descriptions. Keyword retrieval works with the base environment. The `semantic` extra uses the existing local MiniLM model for semantic and hybrid retrieval.

```sh
uv run --locked --env-file .env nextmove db migrate
uv run --locked --env-file .env nextmove grow index
uv run --locked --extra semantic --env-file .env nextmove grow index --semantic
uv run --locked --env-file .env nextmove grow market "Software Engineer" --user-id "$USER_ID"
uv run --locked --extra semantic --env-file .env nextmove grow retrieve "Kubernetes production orchestration" --method hybrid
uv run --locked --env-file .env nextmove grow ask "Which skills are mentioned for PostgreSQL administration?"
```

Rerun the index command after importing or revalidating opportunities so retrieval uses the current stored snapshot. Use `--source`, `--location`, `--employment-type`, or `--company` to narrow the evidence. `grow market` defaults to active India listings. Use `--early-career-only` for classified internships and entry-level postings. The report shows coverage and observation dates, and holds back projects when the cohort is smaller than `--min-sample`.

Questions use a local extractive composer by default. To opt into the OpenAI adapter, configure `NEXTMOVE_LLM_API_KEY` and `NEXTMOVE_LLM_MODEL` in the server environment or the ignored local `.env`, then add `--provider openai` to `grow ask`. The provider receives the question and selected public listing excerpts. Store keys only in server-side configuration. The adapter requires a model that supports structured outputs. [OpenAI Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)

Python callers can use `growth.service.analyze_growth()`, `growth.retrieval.retrieve()`, and `growth.answers.answer()`. See the [evaluation guide](evaluation/README.md#phase-6-retrieval-and-grounding-evaluation) for benchmark results and limits.

## Connect a local AI client with MCP

Install the optional MCP extra after starting PostgreSQL and running the migrations. The server binds to an existing profile UUID chosen in the launch configuration. The profile setup above prints a UUID when it creates a profile. Reuse an existing UUID to keep its skills, projects, and preferences.

```sh
uv sync --locked --extra mcp
```

For Claude Desktop on macOS, open **Settings → Developer → Edit Config** and merge this entry into the existing `mcpServers` object. Replace the absolute paths and `PASTE_YOUR_PROFILE_UUID_HERE`. Find the uv path with `command -v uv`. Restart the client after saving. [Official local client setup](https://modelcontextprotocol.io/docs/develop/connect-local-servers)

```json
{
  "mcpServers": {
    "nextmove": {
      "command": "/absolute/path/to/uv",
      "args": [
        "run", "--project", "/absolute/path/to/nextmove-ai",
        "--locked", "--extra", "mcp",
        "--env-file", "/absolute/path/to/nextmove-ai/.env",
        "nextmove-mcp"
      ],
      "env": {
        "NEXTMOVE_MCP_USER_ID": "PASTE_YOUR_PROFILE_UUID_HERE",
        "NEXTMOVE_MCP_TARGET_ROLE": "Software Engineer"
      }
    }
  }
}
```

Keep the database credentials in the ignored project `.env`. The optional target role drives `career://learning-plan`. If omitted, the resource uses the first saved target role or reports that a role is required. Keyword and TF-IDF ranking run with the MCP extra. For hybrid ranking, add `"--extra", "semantic"` to the launcher arguments and prepare the model using the Phase 4 CLI first. MCP uses the pinned model from the local cache and computes any missing vectors in memory.

For an end-to-end check, save the same JSON as `nextmove-mcp.local.json` outside the repository. Run MCP Inspector with Node.js 24.22.1 or later in the 24.x line. The example uses a memory-only Inspector secret store. [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector)

```sh
export MCP_INSPECTOR_SECRET_STORE=memory
npx -y @modelcontextprotocol/inspector@2.18.0 --cli --config nextmove-mcp.local.json --server nextmove --method tools/list --strict
npx -y @modelcontextprotocol/inspector@2.18.0 --cli --config nextmove-mcp.local.json --server nextmove --method resources/read --uri career://learning-plan
npx -y @modelcontextprotocol/inspector@2.18.0 --cli --config nextmove-mcp.local.json --server nextmove --method tools/call --tool-name search_opportunities --tool-arg text=Apprentice limit=5
```

The server offers read-only access to the selected profile and stored catalogue. Choose a client you trust to receive that data. Its model or hosting provider may process the tool results. `get_application_history` returns application summaries for the bound profile and excludes fixture runs. See the [Phase 7 architecture](docs/architecture.md#phase-7-personal-career-mcp-server) and the [protocol guide](docs/learning.md#phase-7-model-context-protocol).

## Run the career agent from Terminal

Start PostgreSQL, apply the latest migrations and set `NEXTMOVE_MCP_USER_ID` in the ignored `.env` to your saved profile UUID. The default mode uses your PostgreSQL catalogue and profile through local MCP. It runs without an API key. [Phase 16 validation](docs/phase16-agent-validation.md)

```sh
uv run --locked --extra mcp --env-file .env nextmove db migrate
uv run --locked --extra mcp --env-file .env nextmove agent ask \
  "Find AI/ML internships in Bengaluru that match my projects and identify what I need to learn."
uv run --locked --extra mcp --env-file .env nextmove agent ask \
  "Find genuine remote internships available to Indian students."
uv run --locked --extra mcp --env-file .env nextmove agent ask \
  "Analyze my profile and suggest the most valuable project I should build next."
```

For an approved synthetic development experiment, add `--hosted` to opt into a configured model. The terminal asks before sending the goal and bounded context. Use `--approve-provider` to consent to a specific noninteractive turn. The server also requires explicit operator approval, current model pricing and a per-turn spend cap. [Model configuration](docs/model-provider-architecture.md) Tool attempts stream as JSON lines on stderr. The final JSON on stdout includes the run ID, status, evidence, and token usage. Current stored trust findings require independent judgment about legitimacy and availability.

Copy the printed run ID to continue the conversation or inspect the saved trace.

```sh
RUN_ID='PASTE_THE_PRINTED_RUN_UUID_HERE'
uv run --locked --extra mcp --env-file .env nextmove agent ask \
  --continue "$RUN_ID" "What skills should I prioritize for those roles?"
uv run --locked --extra mcp --env-file .env nextmove agent show "$RUN_ID"
```

The defaults are eight tool attempts, 12 model requests, 60 seconds for reasoning and tool execution, and 48,000 tokens. Use `--max-tools`, `--max-seconds`, and `--max-tokens` to change the corresponding bounds. Hosted mode uses the configured input and output prices to estimate cost and disallows further requests when the next request would exceed its budget. Local workflow turns make zero provider requests. The [execution walkthrough](docs/learning.md#phase-8-agent-execution-loop) maps each step to the code.

## Prepare an assisted application

Apply migration `0006` with `uv run --locked --env-file .env nextmove db migrate`. Use the Python service with a stored opportunity UUID and your saved profile UUID. For real listings, the service prepares contact information and, where reviewed project evidence supports it, a role-specific draft. The result includes the original application URL for manual completion. Real portal browser automation requires explicit provider and employer authorization for the intended workflow. [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html#submit-an-application) · [Lever Postings API](https://github.com/Lever/postings-api#apply-to-a-job-posting) · [Ashby application submission](https://developers.ashbyhq.com/reference/applicationformsubmit)

```python
from nextmove_ai.applications.service import prepare_application

# engine is the application's PostgreSQL engine. Both IDs are UUID objects.
application = prepare_application(engine, user_id, opportunity_id)
print(application.preview.target.application_url)
print(application.preview.suggested_answer)
```

To select a previously ingested resume, pass `resume=ResumeUpload(document_id=resume_id, content=pdf_bytes)` using the original PDF. The service verifies ownership and the original file hash. The preview is private and may contain contact data. After you submit on the employer site, you can explicitly log that outcome with `record_manual_submission(engine, user_id, application.id, reviewed_digest=application.digest)`. History labels that entry as applicant-reported.

The Greenhouse, Lever, and Ashby browser adapters support the local fixture forms. To exercise preparation, exact-payload approval, PDF upload, and submission against those fixtures, install the optional browser runtime and run the focused tests.

```sh
uv run --locked --extra applications playwright install chromium
uv run --locked --extra applications --env-file .env sh -c 'NEXTMOVE_TEST_DATABASE_URL="$NEXTMOVE_DATABASE_URL" pytest tests/test_applications.py'
```

See the [application architecture](docs/architecture.md#phase-9-assisted-applications) for state transitions and the [learning guide](docs/learning.md#phase-9-browser-assisted-applications) for the Playwright and DOM concepts.

## Set up integrations and background jobs

Start PostgreSQL and Redis, install the automation extra, and migrate to `0007`. On macOS, make sure Docker Desktop is running. Use a saved profile UUID in `NEXTMOVE_MCP_USER_ID` for the local operator commands.

```sh
docker compose up -d --wait postgres redis
uv sync --locked --extra automation
uv run --locked --extra automation --env-file .env nextmove db migrate
```

### Google authorization

In Google Cloud enable Gmail and Calendar as needed. Create a Desktop OAuth client for each integration you use. Configure your OAuth consent audience and test users in Google Cloud. Set the corresponding `NEXTMOVE_GOOGLE_GMAIL_CLIENT_ID`, `NEXTMOVE_GOOGLE_GMAIL_CLIENT_SECRET`, `NEXTMOVE_GOOGLE_CALENDAR_CLIENT_ID`, and `NEXTMOVE_GOOGLE_CALENDAR_CLIENT_SECRET` in the ignored `.env`. Generate a Fernet key once with `uv run --locked --extra automation python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`. Save it as `NEXTMOVE_AUTOMATION_KEY` outside the database and keep a secure backup. [Google desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app)

Create a dedicated Gmail label such as `NextWork` and apply it to career messages you want processed. The following commands print a Google consent URL in Terminal. Open it in a browser on this Mac and return to Terminal after granting access. Google classifies the chosen Gmail scope as restricted, and provider verification requirements may apply beyond local testing. [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)

```sh
uv run --locked --extra automation --env-file .env nextmove automation authorize gmail --label NextWork
uv run --locked --extra automation --env-file .env nextmove automation authorize calendar
uv run --locked --extra automation --env-file .env nextmove automation setup-calendar --approve
```

Calendar setup creates one secondary calendar. If setup returns `calendar_setup_unconfirmed`, check your Google calendars for an existing NextWork calendar. The setup does not automatically repeat an uncertain creation. GitHub continues to use the existing read-only, repository-specific profile import described above.

### Start and control schedules

Set `NEXTMOVE_AUTOMATION_CATALOG_ENABLED=true` in `.env` to opt into public ATS discovery and freshness jobs. Start one Celery worker and one Beat scheduler in separate terminals. Keep Redis bound to loopback.

```sh
uv run --locked --extra automation --env-file .env celery -A nextmove_ai.automation.celery_app worker --pool=prefork --concurrency=1 --loglevel=INFO
uv run --locked --extra automation --env-file .env celery -A nextmove_ai.automation.celery_app beat --loglevel=INFO
```

Enable each personal workflow you want. Choices are `gmail`, `calendar`, `recommendations`, `reminders`, and `briefing`. Enable both recommendations and briefing to include recent ranked opportunities in the daily update. Calendar also uses follow-ups produced by the reminders workflow.

```sh
uv run --locked --extra automation --env-file .env nextmove automation set gmail on
uv run --locked --extra automation --env-file .env nextmove automation set recommendations on
uv run --locked --extra automation --env-file .env nextmove automation set briefing on
uv run --locked --extra automation --env-file .env nextmove automation status
uv run --locked --extra automation --env-file .env nextmove automation notifications
```

Use `set <workflow> off` to stop new runs. Use `revoke gmail` or `revoke calendar` to clear local credentials and attempt provider revocation. If provider revocation is unconfirmed, remove the app's access in your Google account. Previously created private Calendar events and stored application signals are history and can survive revocation. [Manage Google Account third-party connections](https://support.google.com/accounts/answer/13533235)

Notifications are available through the local command, with optional private Calendar events for follow-ups. There is no Gmail send scope or automated attendee invitation path. Any later externally visible send or invitation must receive applicant approval of the exact recipient and content.

## Start the authenticated REST API

```sh
uv sync --locked --extra api
uv run --locked --extra api --env-file .env nextmove db migrate
uv run --locked --extra api --env-file .env uvicorn nextmove_ai.api.app:app \
  --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

Open [the local API explorer](http://127.0.0.1:8000/docs) or [OpenAPI JSON](http://127.0.0.1:8000/openapi.json). Provision a short-lived bearer token for a saved profile from the trusted operator shell. See the [API contract](docs/api.md) for token issuance, endpoint schemas, curl examples, and resumable agent streams.

## Run checks

See the [Phase 13 testing and evaluation report](docs/phase13-evaluation.md) for security regression coverage, measured AI results, and commands to reproduce the Redis and PostgreSQL integration run.

```sh
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

The automated tests use explicitly synthetic ATS responses, labelled profile documents, and mocked GitHub responses. To run the PostgreSQL integration tests too, provide a PostgreSQL URL with permission to create a temporary schema. The tests migrate a unique schema and remove it at the end.

```sh
uv run --locked --extra api --extra applications --env-file .env sh -c 'NEXTMOVE_TEST_DATABASE_URL="$NEXTMOVE_DATABASE_URL" pytest'
```

Pytest skips PostgreSQL integration tests when `NEXTMOVE_TEST_DATABASE_URL` is unset. MCP and browser tests require their respective extras, and Playwright browser tests require the installed Chromium build. See the [architecture](docs/architecture.md) for current boundaries, the [decision log](docs/decisions.md) for trade-offs, and the [learning guide](docs/learning.md) for how the implementation works.
