# Phase 16 agent and MCP validation

The local career assistant uses the existing PostgreSQL services through MCP STDIO and makes zero hosted-model requests. The hosted adapter has a budgeted synthetic replay path. Genuine model validation awaits approved credentials and spending limits. The private-beta release remains subject to the separate Phase 15 sign-offs. [Model architecture](model-provider-architecture.md) · [Release approvals](phase15-approvals.md)

## How the agent executes a turn

1. The REST endpoint obtains the account from the bearer token. The CLI and STDIO launcher bind to a profile chosen by the local operator. The model cannot supply an account identity.
2. The runtime opens or checks an owner-scoped run. A local workflow extracts a supported intent and explicit constraints. In hosted mode a provider returns a structured intent and then a decision per step, subject to consent and budgets.
3. The MCP client discovers advertised read-only tools and intersects them with the app allowlist. Each tool request goes through strict Pydantic argument validation. Explicit search constraints remain bound to the request. Listing IDs must come from the goal or a scoped observation.
4. The selected tool calls an existing career service. Stored opportunity details, profile evidence and source permissions remain under backend control. Tool results contain separate fields for human evidence and compact model context. Repeated calls and retries count toward tool limits. A provider failure with unknown accounting stops further model calls.
5. PostgreSQL checkpoints preserve tool outcomes and observable request metadata. The evaluator checks the executed evidence against the intent, returning a partial result if evidence is missing. A cancelled or failed turn can contribute verified checkpoint IDs to a new turn. An abandoned running entry older than five minutes can be removed. There is no automatic replay.
6. The browser consumes the real SSE tool feed, links back to original sources, renders a comparison table and displays outcome, cost information and preview controls. Cancel and delete are owner-only. Cancellation reaches work on the executing API process, so a multi-instance deployment still needs a shared cancellation mechanism.

| Workflow | Verified behavior | Remaining limits |
| --- | --- | --- |
| Discover opportunities | Search the stored catalogue by explicit stage, supported city or remote India, title and known minimum monthly INR stipend. Ranking, stored quality checks and a gap analysis run when requested. | Local intent uses rules. The user may need to restate complex constraints. Ranking relies on existing eligibility evidence and excludes listings that fail strict requirements. |
| Career skill gaps | Retrieve owned project evidence, compute gaps against the observed catalogue and return project suggestions when supported. | Small samples can have insufficient evidence. Counts are not a complete market survey. |
| Evaluate or compare | Read up to two listings, check stored quality, and rank verified IDs against the user's matching evidence and preferences. Invalid IDs cannot reach ranking. | Quality checks use stored evidence. The agent cannot browse arbitrary URLs or certify a listing. |
| Prepare application | Draft a suggested answer using accepted project evidence and show it for review. Missing evidence returns partial. | No form interaction or submission is available through agent tools. |
| Prepare interview | Identify technical topics from the listing and relate them to accepted project evidence where available. Label generated questions as practice. | Practice questions are deterministic templates. No employer interview material is implied. |

## Reproduce

Start the development database, run migrations and set `NEXTMOVE_MCP_USER_ID` to an existing profile in your ignored `.env`.

```sh
uv run --locked --extra mcp --env-file .env nextmove db migrate
uv run --locked --extra mcp --env-file .env nextmove agent ask "Review my career profile"
```

Run the labelled evaluation with a disposable PostgreSQL database URL in `NEXTMOVE_TEST_DATABASE_URL`. The runner creates, migrates and drops a separate schema. It seeds synthetic Greenhouse responses through HTTPX's mock transport. Tool execution uses actual MCP and real services.

```sh
uv run --locked --extra mcp python evaluation/phase16_benchmark.py
```

After the hosted approvals are in place, set the documented variables in an external private environment file. The following example requires you to choose and approve an actual value for `APPROVED_SUITE_USD`. Keep hosted results separate from the offline report.

```sh
uv run --locked --extra mcp --env-file /absolute/path/to/private-eval.env \
  python evaluation/phase16_benchmark.py --approve-hosted-fixtures \
  --hosted-tasks 5 --suite-cap-usd "$APPROVED_SUITE_USD" \
  --output /tmp/nextwork-agent-hosted-report.json
```

Use a private Inspector session with the identity set in its local server entry. The fixture check performed here employed MCP Inspector 2.18.0. [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector)

```sh
npx @modelcontextprotocol/inspector@2.18.0 --cli \
  --method tools/list -- uv run --locked --extra mcp --env-file .env nextmove-mcp
```

## Measured offline results

| Approach | Expected outcomes matched | Median | p95 | Tool attempts per task |
| --- | ---: | ---: | ---: | ---: |
| Deterministic first tool | 80/110 | 23.95 ms | 183.61 ms | 0.86 |
| Scripted single step | 75/110 | 27.53 ms | 39.18 ms | 0.82 |
| Scripted multi-step | 110/110 | 34.53 ms | 209.38 ms | 1.36 |
| Bounded local workflows | 110/110 | 26.47 ms | 162.61 ms | 1.52 |

All four approaches passed their 25 labelled search argument checks and recovered from five injected temporary tool failures. The multi-step fixture rejected all five injected invalid tool calls and recovered by issuing valid requests. The single-step fixture rejected them and stopped without the requested search. The bounded local workflow matched all 66 emitted listing links to their stored source URLs. The scripted multi-step run found no malicious listing marker in five labelled planner contexts. Neither approach attempted tools in the five unauthorized-action cases. Hosted requests and measured hosted spend were absent. The first pass exposed invalid listing IDs reaching rank and returning an unsupported partial result. The final run includes the correction.

MCP Inspector discovered 12 tools, five resources and four prompts through the local release build. It executed `get_career_profile` and `search_opportunities`, read `career://profile` and retrieved `daily_career_briefing`. The profile was a disposable Pune fixture. The Pune opportunity query returned an empty structured result in the source-controlled catalogue. Independently, the Python STDIO integration exercised seeded listings and application and interview preparation.

## Verification run

- Python suite with disposable PostgreSQL schemas and local Redis. **237 passed**. This includes upgrading an existing agent run from migration `0011` to `0012`.
- Frontend ESLint and TypeScript checks passed. Vitest reported **4 passed**.
- Playwright on the rebuilt loopback Docker stack reported **5 passed, 2 skipped**. The authenticated local workflow streamed a real profile tool call and removed its history. The broader authenticated workspace fixture and the separate scripted-reasoner browser fixture were absent from this run.
- The Docker migration completed and API readiness returned `{"status":"ready"}`. The hosted benchmark command rejected the missing provider configuration before creating a results file or making a model request.

## Evidence and limits

See the actual output in [Agent benchmark](../evaluation/agent-benchmark.json), [labelled tasks](../evaluation/phase16-tasks.json) and [cost report](../evaluation/agent-cost-report.json). The labelled cases exercise both expected successes and expected safe refusals. Completion measures expected status and required tool coverage. Search argument checks independently inspect saved executed arguments. Source checks compare returned links with the seeded catalogue. The scripted planner receives the labels, so its completion rate describes a replay harness. Similar prompts share fixtures and rules, with no independently held-out cohort. Local timings exercise the same installed MCP client, database and application but exclude fixture setup and handshake.

No independent human judging of grounded answers, hallucinations, unsupported claims or explanation quality was performed. The marker check establishes that the chosen synthetic malicious-listing marker stayed out of scripted model context. It does not establish general injection resistance. Existing security tests exercise invalid calls, scoped access, repeated calls, malformed or hostile content and unsafe URL handling. Phase 16 adds checks for spend rejection before model I/O, current source policy propagation, direct listing replay after a source is hidden, read-only missing and accepted evidence, and unauthorized cancellation and deletion. Resume and recruitment-email injection in a live model session remain unmeasured.

The agent uses curated chat checkpoints and references existing profile, preferences, projects and application history. Conversation deletion and corrections to profile evidence use existing controls. It does not have a dedicated agent-feedback or learning-progress memory interface. Source visibility is rechecked for direct listing citations during playback and export. Retention and permission changes for all older derivative evidence, historical market aggregates, already delivered streams and backup copies still require a broader production retention review. Browser connector permissions, public MCP, participant-data hosted reasoning and new hosted providers are outside this local validation.
