# Phase 13 verification and security review

Measured on 9 December 2026 IST on Apple Silicon with PostgreSQL 16.16, Redis 7.4.12, Chromium and the production Next.js build. PostgreSQL tests used disposable schemas. Browser tests used a disposable account and local ATS fixtures for any automated submission. No real application was submitted. The evaluation data is for evaluation only.

## Software verification

| Layer | Evidence |
| --- | --- |
| Python suites | 211 passed in 31.78 s with PostgreSQL and Redis enabled. Includes discovery, storage, profiles, recommendations, trust, retrieval, orchestration, applications, integrations and REST. |
| Migrations | Fresh schema upgrades ran in integration setup. A populated revision 0002 profile survived upgrade to 0008 and a repeat migration. |
| REST and frontend contract | Ownership, rate limits, upload validation, application review and SSE replay passed. Regenerating TypeScript from 31 OpenAPI paths, 35 operations and 96 schemas produced a byte-for-byte match with the frontend types. |
| Frontend | 4 Vitest and 5 Chromium Playwright tests passed. ESLint, TypeScript and the production build passed. Browser coverage includes sign-in, onboarding, uploads, opportunity search, application review and assistant streaming. |
| MCP | Real STDIO tool discovery and calls passed against PostgreSQL. Tests check scoped profile access, rejected startup identity and database-level read-only enforcement. |
| Background work | A Celery worker consumed a delivery through real Redis on a separate queue with a test handler. PostgreSQL tests exercise task retries, idempotent slot claiming, duplicate email events and mocked Google revocation. Beat scheduling was tested at the due-slot logic level. |
| Python tooling | Ruff lint and formatting checks passed. |

The first evaluation runs failed because the harness referenced the wrong extraction field and supplied an incomplete profile-tool fixture. Both harness errors were corrected. The labelled discrepancies and incomplete tasks below remain visible in the results. [Machine-readable results](../evaluation/phase13_results.json)

## Evaluation results

Benchmark latencies are medians from this machine. Ranking timings are warm calls and exclude model load, database round trips and network time. The hybrid run included embedding generation on MPS. All labels and baselines are small and authored.

| Recommendation method | Precision@10 | NDCG@10 | Median latency |
| --- | ---: | ---: | ---: |
| Keyword overlap | 0.525 | 0.948 | 1.65 ms |
| TF-IDF | 0.525 | 0.967 | 2.66 ms |
| MiniLM hybrid, MPS | 0.525 | 0.986 | 38.30 ms |

Ranking used four profiles, 24 representative synthetic listings and 20 timed calls per method. Hybrid improved ordering and kept Precision@10 unchanged on this set. The raw results include tail latency, peak process memory and per-profile ranks.

| Retrieval method | Hit@5 | Recall@5 on known targets | Extractive answers citing a labelled target | Literal support in cited passages | Median retrieval latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Keyword | 5/6 | 0.750 | 4/6 | 16/16 facts | 17.35 ms |
| Semantic | 6/6 | 1.000 | 6/6 | 16/16 facts | 21.02 ms |
| Hybrid | 6/6 | 0.917 | 6/6 | 16/16 facts | 24.68 ms |

Retrieval used six labelled queries against the stored real catalogue with partial relevance labels. Literal support verifies that the returned fact is present in the cited text. It leaves contextual entailment, completeness and hosted generation unmeasured.

| Profile extraction on eight synthetic text PDFs | Precision | Recall |
| --- | ---: | ---: |
| Literal label baseline, exact fact field and value | 1.000 | 0.625 |
| Current extractor, exact fact field and value | 0.750 | 0.750 |
| Literal vocabulary baseline, exact skill and evidence type | 0.375 | 0.333 |
| Current extractor, exact skill and evidence type | 1.000 | 1.000 |

The extractor matched 6 of 8 labelled facts and all 9 labelled skill-evidence pairs. It missed an unlabelled email and split one wrapped education entry into two. Median PDF parsing and extraction took 0.69 ms. This fixture does not capture layout diversity, scans or OCR.

| Other evaluation | Actual result |
| --- | --- |
| Trust warnings, 26 labelled listings | 8 true positives, 16 true negatives, 1 false positive and 1 false negative. Precision and recall were 88.9%. A majority baseline would miss all 9 warning cases. Quality gaps matched all 26 labels. |
| Application preparation, 4 fixture forms and 14 labelled fields | Deterministic adapters mapped or withheld 14/14 correctly in 0.013 ms median for the preview mapper. Literal field-name matching achieved 8/14. All 5 fields labelled “withhold” were withheld. Browser submission was covered separately on local fixtures. |
| Single-tool rule baseline, 7 tasks | 5/7 exact tool sequences and 5/7 completed tasks under the fixture scoring rule. Median runtime was 18.98 ms. |
| Scripted multi-step runtime, same 7 tasks | 6/7 exact tool sequences and completions in 22.52 ms median. Three invalid calls were blocked before execution. An incomplete project plan ended partial. |
| Hosted AI cost per completed task | Unmeasured. This checkout lacks hosted credentials. The API regression verifies an estimate of USD 0.00018 for a known fixture token count and configured rates. The trace stores usage and the API leaves estimates unset for missing rates or incomplete usage. |

An agent task counts as complete only when the runtime reports completion and the executed tool sequence matches the label. The agent comparison measures deterministic orchestration over fixture decisions, fixture tool responses and real persistence. It does not estimate live LLM selection accuracy. The measured median runtime and per-task timing are in the raw artifact. Live provider latency, token cost and groundedness need a consented end-to-end run.

## Security evidence and fixes

| Surface | Evidence and remaining scope |
| --- | --- |
| Prompt injection and malicious listings | The real MCP integration test verifies that instructions embedded in a synthetic listing are absent from the downstream model payload. User-visible evidence remains attributed. Product ranking and trust fixtures exercise untrusted description text. Hosted prompt-injection resistance is unmeasured. |
| Cross-user access and tools | REST covers document, application and agent run isolation. MCP binds identity to its launch context and uses PostgreSQL read-only transactions. The orchestrator blocks unavailable tools, invalid arguments and unobserved listing IDs. |
| OAuth | Encrypted grants are bound to owner, OAuth client and generation. Refresh now checks the active generation before and after the provider call. A late response after revocation is discarded, and an error for an obsolete refresh token cannot erase a newer token. Tests simulate both races. A provider request already sent can still complete. |
| Application approval and navigation | Fixture preparation withholds recognized fields when their input type conflicts with the expected contact or answer type. Tests cover digest mismatches, changed PDFs or form structure, manual-only portals, concurrent submission, unknown outcomes, redirects and human-interaction gates. No production ATS permission or form accuracy was tested. |
| SQL and outbound HTTP | Quoted search strings ran through parameterized PostgreSQL queries. Trust probes recheck allowed hosts, URL paths and public DNS answers at redirects, then connect to a vetted address. Tests verify denial before contacting untrusted destinations. DNS and transport fault simulation do not certify deployment egress. |
| File uploads | Tests exercise invalid, encrypted and oversized PDFs and document ownership. Upload limits apply before parsing. Extraction still runs in the application process. |
| Logging and secrets | REST emits JSON with a server-generated request ID, route template, status and elapsed time. Agent lifecycle and tool records use that ID plus the owner-scoped run ID. Stream failures emit an exception type and close the stream for replay. Tests verify that query markers, bearer tokens, goals and exception messages do not enter these application logs. Secret detection findings were local examples, test fixtures, dependency hashes and known digests. Ignored environment files stayed out of versionable paths. |
| Dependency advisories | pip-audit 2.10.1 checked 92 resolved Python runtime distributions including extras applicable on this host. pnpm 11.25.0 reported 432 nodes in its frontend audit. Both returned zero known advisories in the queried databases. Linux-specific dependencies, container OS packages and a deployment image scan remain outside these results. [Python scanner](https://github.com/pypa/pip-audit) · [Frontend scanner](https://github.com/pnpm/pnpm/blob/main/pnpm/docs/cli/audit.md) |

Use the documented Uvicorn launcher with access logging disabled so server access logs do not separately include paths and query strings. Keep upstream proxy logging, telemetry and backup access scoped independently. The application keeps owner-scoped private documents and traces in PostgreSQL for product functionality.

## Remaining work, in priority order

1. **Before any wider deployment:** Isolate PDF parsing with enforceable CPU, memory and time limits. Exercise production ingress limits, egress policies, rate limits, proxy log redaction and distributed request load in staging. Configure retention and access policies for document content, agent traces, and expiring authorization and rate-limit records.
2. **Before making model-quality or cost claims:** Run a consented hosted-model evaluation with representative prompts and publicly shareable or synthetic context. Measure groundedness by semantic entailment, tool selection and task completion by labelled outcomes, and end-to-end latency and cost using provider usage. Include prompt-injection resistance and retries.
3. **Improve quality on independent data:** Expand the résumé, ranking, retrieval and suspicious-listing datasets. Include varied résumé layouts, source coverage and more trust edge cases. Inspect the fee-notice false positive and missed voucher demand. Keep held-out data for regression checks.
4. **Before release:** Re-audit the shipped Linux and Docker dependency graph, test the Redis worker and Beat under recovery and load, and exercise live OAuth consent and revocation with a dedicated test account. Employer submission stays fixture-only pending independently verified automation permission.

## Reproduce

From the repository root, use the existing PostgreSQL and a dedicated test Redis database. The test suite manages disposable PostgreSQL schemas. The evaluation file is optional.

```sh
uv run --locked --extra api --extra applications --extra semantic --env-file .env sh -c \
  'NEXTMOVE_TEST_DATABASE_URL="$NEXTMOVE_DATABASE_URL" NEXTMOVE_TEST_REDIS_URL=redis://127.0.0.1:6379/15 NEXTMOVE_EVAL_OUTPUT=/tmp/nextmove-labelled.json pytest -q'
```

[Evaluation commands for ranking, retrieval and warning classification](../evaluation/README.md) · [Playwright and frontend commands](frontend-qa.md)
