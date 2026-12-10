# Phase 16 model provider architecture

The career agent defaults to a deterministic workflow. The existing provider boundary is `Reasoner.decide(ModelRequest[T]) → (T, Usage)`. A provider produces a typed `Intent` or `Decision`. The application validates the returned data, validates the selected MCP tool and its arguments, checks the account and source permissions and executes authorized tools. A decision may reference successful evidence steps. The application assembles the result from those observations.

## Capability and implementation review

| Provider or runtime | Structured decisions and tool execution | Streaming, limits and accounting | Phase 16 validation |
| --- | --- | --- | --- |
| OpenAI Responses | Existing HTTPX adapter. It requests strict JSON Schema and handles incomplete, missing and invalid responses. The application executes MCP tools after validation. | Official response streaming and token usage are available. This adapter reads completed response envelopes and reconciles input and output usage. Its configured model determines the context window. The application applies a lower budget and a 600-token output cap per request. | Request shape, HTTP responses, retries and accounting exercised with scripted fixtures. Live API validation awaits approval, a credential and budget. [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) · [Responses API](https://platform.openai.com/docs/api-reference/responses/create) |
| Anthropic Messages | Strict tool inputs and JSON outputs are documented. | The official Messages API documents streaming, model-specific windows, and usage accounting. A future adapter must handle its own envelopes, refusal/error states and stop reasons. | Documentation reviewed. An account and compatible model are needed to add and validate a connector. [Anthropic structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) |
| Gemini API | Gemini supports a subset of JSON Schema. Combining structured output and native tools depends on the model and integration. | Use the selected model's supported transport, context and usage mechanisms. | Documentation reviewed. A project credential and approved model are needed to add and validate a connector. [Gemini structured output](https://aistudio.google.com/docs/structured-output) |
| Ollama | The local API documents JSON Schema output. Tool support depends on the installed model. | Local streaming and context settings differ from hosted APIs. Record the exact model tag, context config and observable throughput on Apple Silicon. | Documentation reviewed. A running local runtime and licensed model are needed to add and validate a connector. [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs) |

## Execution and accounting

The application sends system instructions separately from JSON context. The planner receives a bounded list of earlier listing IDs and structured observation summaries, such as vocabulary keys and counts. Original listing and resume text, recruitment email bodies, repository content, validation logs and complete profile records stay out of planner observations. A user can still choose to type sensitive information into a goal, including a prior goal used for a follow-up. Consent covers that transfer. Server-side tools enforce access independently of the model.

The OpenAI adapter uses a fixed HTTPS destination, a timeout, redirects disabled and `store=false`. Review the provider's actual retention terms separately. Credentials stay in the backend environment and are excluded from the MCP subprocess. The subprocess receives explicitly configured account identity, database connection and the source-policy flag. MCP uses PostgreSQL read-only transactions.

Hosted evaluation is enabled only through explicit configuration, including model ID, a server secret, operator approval, current input and output USD rates and a positive per-run budget. The runtime reserves UTF-8 bytes as a conservative token proxy for input and schema, includes framing and output headroom, and stops on incomplete accounting. A rate limit may receive one bounded retry. A connection failure can leave billing unknown. Vendor billed cost can differ from the estimate. The app does not enforce aggregate spending across processes or API clients. Set a provider-side project budget or other charge control for that boundary, then reconcile invoices. The synthetic benchmark can separately divide a suite cap across its selected tasks.

The SSE feed streams actual tool start and finish events and the final evidence snapshot. Model deltas and hidden reasoning are outside the frontend stream. Provider-request metadata records model name, request and attempt numbers, timestamps, status, usage and normalized error. Model output, raw requests and hidden reasoning are absent from these events.

## Configuration

Set these variables in a server-only development environment after approval. Run the optional hosted suite from an isolated development database containing synthetic records. The strict source-controlled release rejects hosted reasoning until external processing rights and the launch path are reviewed. The separate Phase 6 explanation adapter has its own configuration and remains outside these Phase 16 measurements.

| Variable | Purpose |
| --- | --- |
| `NEXTMOVE_LLM_PROVIDER=openai` | Select the implemented hosted adapter |
| `NEXTMOVE_LLM_MODEL` | Exact supported model ID or available pinned snapshot |
| `NEXTMOVE_LLM_API_KEY` | Server-side project credential |
| `NEXTMOVE_AGENT_HOSTED_APPROVED=true` | Operator authorization for this environment |
| `NEXTMOVE_AGENT_MAX_USD_PER_RUN` | Positive estimate limit for a single turn |
| `NEXTMOVE_AGENT_INPUT_USD_PER_MILLION`, `NEXTMOVE_AGENT_OUTPUT_USD_PER_MILLION` | Prices in USD for the exact model and billing arrangement |

There is no cross-provider fallback or shared private prompt cache. Existing growth and recommendation services own retrieval and embedding reuse. Phase 16 does not create a second vector store or silently switch models.
