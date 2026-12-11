# NextWork REST API v1

The server publishes the complete request and response schemas at `/openapi.json`. Swagger UI is at `/docs`. The local URL is `http://127.0.0.1:8000`.

## Authorization and conventions

Browser users authenticate with an invite-gated email flow. Operators can issue a time-limited bearer token for an existing profile. The default lifetime is 24 hours. `--hours` accepts 1 through 168. Each token is printed once, and PostgreSQL stores only its digest. Clients send it in the `Authorization: Bearer ...` header. The server derives the owner from the token on every authenticated request. `DELETE /v1/auth/session` revokes the calling token. Browser Google consent requires approved Web OAuth clients. Local CLI consent remains available where permitted.

All protected routes use `/v1`. Health checks are public. The successful response is JSON unless the table specifies 204 or SSE. List routes accept `limit` (1–50, default 20) and `offset` (0–10000, default 0). Lists return `items` and `next_offset`, with null indicating the end of the available page range. Pagination reflects the current database snapshot per request. Rate limits are 180 requests per network peer and 60 per account per minute. A 429 includes `Retry-After`. Each request has an `X-Request-ID`.

```json
{"error":{"code":"not_found","message":"The requested resource is unavailable.","request_id":"..."}}
```

A resource owned by another account returns 404. Missing, expired and revoked tokens return 401. Invalid inputs return 422, oversized uploads return 413, approval or active-run conflicts return 409, unavailable dependencies return 503, and unexpected failures return a generic 500. Error responses omit bearer tokens, SQL and provider payloads.

## Endpoints

| Method and path | Input and output |
| --- | --- |
| `GET /health/live` | Process liveness. |
| `GET /health/ready` | PostgreSQL availability and expected migration revision. |
| `GET /v1/auth/me` | Account UUID and token expiry. |
| `DELETE /v1/auth/session` | Revoke the current token. 204. |
| `GET /v1/profile` | Owned professional profile, preferences, skills and evidence. |
| `PUT /v1/profile` | Replace the saved `ProfileInfo` fields. 204. |
| `PUT /v1/profile/preferences` | Replace `CareerPreferences`. 204. |
| `POST /v1/profile/projects` | `ProjectInput`, returns the new or matched project document. 201. |
| `PATCH /v1/profile/evidence` | `EvidenceReview`, returns the reviewed item. |
| `GET /v1/documents` | Paginated document metadata scoped to the calling profile. |
| `POST /v1/documents` | Multipart `file`, optional `kind=resume|research` and `contribution_attested`. Accepts PDFs up to 8 MiB. 201. |
| `GET /v1/documents/{document_id}` | Owned extracted text, facts, metadata and evidence. |
| `PATCH /v1/documents/{document_id}/facts` | `FactReview`, returns the reviewed fact. |
| `GET /v1/opportunities` | Paginated search with `q`, repeatable `location`, optional `stage`, `india_only=true` and `status=active|unavailable|all`. |
| `GET /v1/opportunities/{opportunity_id}` | Stored posting and source attribution. |
| `GET /v1/opportunities/{opportunity_id}/trust` | Stored-evidence trust and completeness report. |
| `GET /v1/recommendations` | Owned ranking with `method=keyword|tfidf|semantic|hybrid|evidence`, `limit` (1–20), `strict`, `india_only`, optional `opportunity_id`, and `include_irrelevant`. Returns a capped sample of exclusions and their total count. |
| `GET /v1/career/evidence` | Provenance-preserving profile relationship view. Optional `role` includes catalogue evidence. |
| `GET /v1/career/saved` | Paginated account bookmarks for visible listings. |
| `GET/PATCH/DELETE /v1/career/feedback/{kind}/{target}` | Read, update or clear private feedback for an opportunity, project or application. PATCH accepts the corresponding fields and does not change application state. |
| `GET /v1/career/market` | Sample and demand for a required `role`. Optional `early_career_only`. |
| `GET /v1/career/gaps` | Gap report against the calling profile. Required `role` and optional `early_career_only`. |
| `GET /v1/career/search` | Public passage retrieval with `q`, optional `location`, `method=keyword|semantic|hybrid`, `limit` (1–30). Returns citations and index coverage. |
| `GET /v1/learning-plan` | Growth report for `role` or the first saved target role. Can return `target_role_required`. |
| `GET /v1/applications` | Paginated owned application history. |
| `POST /v1/applications` | Form `opportunity_id`. Optional pair `resume_id` and multipart `resume` containing the original PDF. Returns the manual preview and review digest. |
| `GET /v1/applications/{application_id}` | Owned application preview and state. |
| `POST /v1/applications/{application_id}/manual-submission` | JSON `reviewed_digest`. Records applicant-reported submission. |
| `GET /v1/approval-requests/{application_id}` | Review payload, digest and state for the owned application. |
| `POST /v1/approval-requests/{application_id}/approve` | JSON `reviewed_digest`. Calls the shared approval service. Current real-portal manual previews return 409 since they are ineligible for automated approval. |
| `POST /v1/agent/runs` | JSON `goal`, optional owned `previous_run_id`, and `mode` as `local` or `model`. Local turns use MCP without provider consent. The legacy default `model` requires `approve_provider: true` and approved hosted configuration. Returns the run UUID and stream URL. 202. |
| `GET /v1/agent/runs` | Paginated owned turns with parent IDs linking a conversation. |
| `GET /v1/agent/runs/{run_id}` | Owned run status and available result. |
| `POST /v1/agent/runs/{run_id}/cancel` | Cancels an owned turn on the executing API process. Returns 204 or 409 if another process owns its execution. |
| `DELETE /v1/agent/runs/{run_id}` | Removes an owned terminal turn and its trace. Returns 204 or 409 for a current running turn. |
| `GET /v1/agent/runs/{run_id}/events` | Authenticated SSE. See the contract below. |
| `GET /v1/integrations` | Account workflow settings, integration status and recent runs. |
| `DELETE /v1/integrations/{provider}` | Gmail or Calendar. Clears the local grant and reports whether provider revocation was confirmed. |
| `PUT /v1/integrations/workflows/{workflow}` | JSON `enabled` for `gmail`, `calendar`, `recommendations`, `reminders`, or `briefing`. |
| `GET /v1/notifications` | Paginated owned notifications and optional Calendar reference. |
| `GET /v1/account/export` | Owner-scoped NDJSON download with a final `{"complete":true}` record. Credentials and original PDF bytes are excluded. |
| `POST /v1/account/deletion` | JSON `{"confirmation":"DELETE MY ACCOUNT"}`. Returns 204 and revokes account access. Active integrations or work return 409. |
| `GET /v1/beta/feedback` | Latest feedback for the calling account or null. |
| `PUT /v1/beta/feedback` | Replace the account's voluntary response. Returns 204. The OpenAPI schema describes the bounded counts, ratings and choices. |

Deployment limits are environment-configurable. Daily quotas reset at 00:00 UTC. A quota rejection returns 429 with `daily_quota_reached` and a `Retry-After` header. [Deployment limits](deployment.md#monitoring-errors-and-cost-controls)


Semantic modes require `NEXTMOVE_API_SEMANTIC=true`, the `semantic` extra and a cached pinned model. Otherwise they return 503. The HTTP service reads indexed public material and returns passages or scores. It does not expose vector fields, a private profile index or prediction probabilities.

## Curl examples

Start the server from the repository root using the README setup. Set `PROFILE_UUID` to your existing profile ID and `DOCUMENT_PATH` to a local PDF before running these examples.

```sh
TOKEN="$(uv run --locked --extra api --env-file .env python -m nextmove_ai.api.tokens "$PROFILE_UUID")"
BASE=http://127.0.0.1:8000

curl -fsS -H "Authorization: Bearer $TOKEN" "$BASE/v1/auth/me"
curl -fsS -H "Authorization: Bearer $TOKEN" \
  "$BASE/v1/opportunities?q=engineer&location=bengaluru&stage=internship&limit=5"
curl -fsS -H "Authorization: Bearer $TOKEN" \
  -F "file=@$DOCUMENT_PATH" -F "kind=resume" "$BASE/v1/documents"
```

Configure `NEXTMOVE_LLM_API_KEY` and `NEXTMOVE_LLM_MODEL` on the server for agent requests. Sending `approve_provider: true` approves hosted reasoning for that turn. Use the returned run UUID for a stream or send it as `previous_run_id` in a later request.

```sh
curl -fsS -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"goal":"Find internships in Bengaluru","mode":"local"}' "$BASE/v1/agent/runs"

RUN_ID='PASTE_THE_RETURNED_RUN_UUID'
curl -N -fsS -H "Authorization: Bearer $TOKEN" "$BASE/v1/agent/runs/$RUN_ID/events"
curl -N -fsS -H "Authorization: Bearer $TOKEN" -H 'Last-Event-ID: 2' \
  "$BASE/v1/agent/runs/$RUN_ID/events"
```

Agent results include token usage and optionally `estimated_usd`. Set both `NEXTMOVE_AGENT_INPUT_USD_PER_MILLION` and `NEXTMOVE_AGENT_OUTPUT_USD_PER_MILLION` to the applicable USD rates. The estimate is absent when rates are omitted or run usage is incomplete. The acceptance response's `X-Request-ID` correlates with the agent run ID in the server's structured operational logs. Those logs omit request and tool payloads. [Observability and verification](phase13-evaluation.md)

### Event stream

SSE uses UTF-8 `text/event-stream`. The stream has JSON payloads, event names and integer IDs. A step's `tool_started` ID is `2 × step − 1` and carries step, tool and attempt. Its `tool_finished` ID is `2 × step` and carries the observable outcome, evidence and any safe error. `run_finished` has ID 100 and carries the same result model as the run detail route. `stream_error` reports a transient read failure without a cursor ID. Normal streams may close after 30 seconds. Reconnect with the most recent ID and stop on `run_finished`. Browser clients should consume via streaming `fetch` so they can send bearer headers. Tool execution is supervised independently of the stream, and progress is replayed from PostgreSQL.

## Deployment boundary

Use explicit `NEXTMOVE_API_ORIGINS` entries for browser origins and TLS on a public-facing reverse proxy. Configure the proxy's body and time limits, disable buffering on SSE routes, and trust forwarding headers only from that proxy when using a forwarded peer address. Keep database credentials and LLM keys in the server environment. Shared rate counters use PostgreSQL across HTTP processes. Expired token rows and inactive rate-counter buckets can be pruned as part of database maintenance.

Agent workers are supervised tasks in the HTTP process. Graceful shutdown cancels active turns. A hard process failure can leave an unfinished checkpoint for inspection, with no automatic replay. Use a completed or partial run ID for continuation. REST exposes neither public MCP transport nor external application submission. Real application automation requires a future authorized portal integration.


## Phase 18 workspace routes

The browser uses the same authenticated owner across devices. Email request only acknowledges receipt, and verification consumes a one-use link. Participant SMTP and Google access require environment configuration.

| Route | Function |
| --- | --- |
| `POST /v1/auth/email/request` | Request login, registration or recovery using a verified inbox. Registration requires an invite and consent. |
| `POST /v1/auth/email/verify` | Redeem the one-use code and return an expiring server session. |
| `GET /v1/auth/consent`, `DELETE /v1/auth/sessions` | Get consent version and timestamp, or revoke all sessions. |
| `GET /v1/workspace/items/{kind}`, `PUT/DELETE /v1/workspace/items/{kind}/{key}` | Manage typed account preferences, calendar, résumé, interview and draft message records. |
| `POST /v1/workspace/import` | Explicit validated import of device bookmarks and preferences. |
| `GET /v1/workspace/deadlines` | Scope-filtered published programme deadlines. |
| `GET /v1/workspace/interview/{id}`, `GET /v1/workspace/resume/{id}` | Listing-backed practice and résumé suggestions using the authorized profile. |
| `GET /v1/workspace/communication/{id}?purpose=follow-up` | Prepare a message draft from an owned application. |
| `GET /v1/documents/{id}/original` | Download an owned retained original résumé PDF. |
| `GET /v1/application-capabilities` | Declare real manual and fixture application support. |
| `POST /v1/integrations/google/{provider}/start`, `POST /v1/integrations/google/complete` | Controlled web OAuth initiation and callback exchange. |
| `PUT /v1/integrations/mail/{signal_key}`, `DELETE /v1/integrations/mail/data` | Review an owned signal or remove retained mail data after disconnect. |
| `POST /v1/workspace/github/import` | Operator-approved import from one repository with a per-request read credential. |

[Phase 18 operating boundaries](phase18-product-functionality.md)

### Phase 20 beta research

All endpoints below require the owning account bearer through the API or same-origin web session. Administration also requires the separate `NEXTMOVE_BETA_OPERATOR_IDS` role.

| Method and route | Behavior |
| --- | --- |
| `GET /v1/beta/analytics` | Read participant and optional analytics status. |
| `PUT /v1/beta/analytics` | Set analytics consent. Disabling deletes prior activity events in the same transaction. |
| `POST /v1/beta/events` | Submit one allowed action name. No additional payload fields. A non-opted-in account leaves no record. |
| `POST /v1/beta/reports` | Submit a category, optional bounded comment, optional diagnostic UUID and satisfaction. |
| `PUT /v1/beta/judgments/{opportunity_id}` | Record voluntary structured relevance judgment for a visible opportunity and store paired server-generated scores when available. |
| `GET /v1/beta/admin/metrics` | Aggregate cohort status, observed participation, research, sources, reliability and study gate. |
| `GET /v1/beta/admin/reports` | Latest private report queue with category and deterministic severity. |
| `GET/POST /v1/beta/admin/invites` | List or create expiring adult cohort invitations. Enrollment must be open to create. No delivery is performed by this endpoint. |
| `DELETE /v1/beta/admin/invites/{invite_id}` | Expire an unredeemed invitation immediately. |

The existing beta satisfaction form also accepts `trust_usefulness` and `career_usefulness` ratings from one to five. [Study and enrollment setup](phase20-beta-validation.md)
