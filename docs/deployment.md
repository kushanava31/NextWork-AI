# NextWork private beta operations

See the [release clearance record](release-clearance.md) for the newer PostgreSQL and browser candidates, exact permission requests and outstanding participant launch gates.

## Local and target architecture

The original root Compose file remains the fast development path for PostgreSQL and Redis. The deployment bundle in `deploy/compose.yaml` starts a separate full stack. Docker Desktop builds Linux ARM64 natively on Apple Silicon. The proposed cloud target is one Linux AMD64 VM in an India region, with an encrypted volume, an HTTPS reverse proxy on the host and encrypted backups in separate storage. Start sizing around 2–4 vCPU and 8 GiB for a small invite cohort, then measure memory, disk and request latency. A managed database becomes useful when recovery objectives require it. Retain one Beat scheduler and one worker at first. Hosted inference and Chromium automation would be separate sources of cost and stay disabled in the baseline. This is a single-host design and a host outage can interrupt service. No cloud provider or spending plan was selected.

Only Next.js publishes a loopback port. FastAPI, PostgreSQL and Redis have no mapped host ports. Web access is through the Next.js backend-for-frontend, which verifies same-origin writes and keeps bearer credentials server-side. Run the optional Chromium job in its own non-root container with no network, credentials or persistent browser storage. It runs a synthetic form check. The actual application automation tests run against local fixtures in CI. Remote MCP is unnecessary for the beta and no MCP HTTP port is exposed. [Local MCP configuration](developer-guide.md#connect-a-local-ai-client-with-mcp) · [Architecture](architecture.md)

## Boot on this Mac

Use Docker Desktop with its CLI and credential helper on PATH. The following starts a dedicated Compose project on port 3100. Keep the same secret directory across restarts. Use a fresh directory only for a fresh stack.

```sh
export PATH="/Applications/Docker.app/Contents/Resources/bin:$PATH"  # macOS if needed
export NEXTMOVE_DEPLOY_PROJECT=nextmove-beta
export NEXTMOVE_SECRETS_DIR="$HOME/.nextmove-beta-secrets"
deploy/init-secrets.sh "$NEXTMOVE_SECRETS_DIR"  # first time only
docker compose -p "$NEXTMOVE_DEPLOY_PROJECT" -f deploy/compose.yaml up --build --wait
deploy/ops.sh status
```

Open [the local deployment](http://127.0.0.1:3100/). Only use the commands below on the named intended stack. Create a profile after the participant opts in to the beta. Issue a short-lived token and pass it privately through the agreed channel. The command prints it once. The browser exchanges it for an HttpOnly session. Use the existing token lifetime bounds and prefer one token per participant.

```sh
docker compose -p "$NEXTMOVE_DEPLOY_PROJECT" -f deploy/compose.yaml exec -T api \
  python /app/boot.py python -c 'from nextmove_ai.profile.service import create_user; from nextmove_ai.storage.database import open_database; print(create_user(open_database()))'
# Set PROFILE_UUID to the newly printed UUID.
docker compose -p "$NEXTMOVE_DEPLOY_PROJECT" -f deploy/compose.yaml exec -T api \
  python /app/boot.py python -m nextmove_ai.api.tokens "$PROFILE_UUID" --hours 24
```

Optional browser smoke command:

```sh
docker compose -p "$NEXTMOVE_DEPLOY_PROJECT" -f deploy/compose.yaml run --build --rm browser
```

## Release configuration and migration workflow

Copy the appropriate environment example from `deploy/` into a private environment file. Export those settings before invoking Compose or the operator script. For staging, set the approved HTTPS origin before building Next.js so static metadata and runtime origin checks agree. The web container automatically requires a secure cookie for HTTPS. Use a host TLS reverse proxy configured with that origin. The example Caddyfile has a reserved domain and requires replacement. Keep the loopback bind, disable query and body logging, and configure the proxy for streaming SSE and request size and connection limits.

The DB initializes an administrator and a separate non-superuser application/schema-owner role. The administrator installs pgvector and owns backup operations. Containers read assigned files from `/run/secrets`. PostgreSQL and Redis volumes store data separately. The host directory has mode 0700 and the files can be read by the assigned mount users, so restrict host and Docker administrator access. A secret manager may provision those files at deploy time. Keep session and database passwords out of image layers, command-line arguments, CI variables printed to logs, and the repo. Rotating the web key invalidates active cookies. Rotating database and Redis passwords also requires an explicit server-side rotation and coordinated restart. Replacing a secret file alone leaves the initialized password unchanged. Keep integration and model credentials in separate mounted files when enabling them in an approved override.

The one-shot `migrate` container runs Alembic before web application readiness. Stop writers, back up the database, and run the candidate migration in a maintenance window. Readiness checks the exact schema head. Keep the previous image available. A database-breaking change needs a tested rollback or restore into a fresh database. Do not point older application code at a newer unsupported schema. Release the AMD64 images built and scanned in CI by immutable digest. The repository includes verification jobs with no registry publish or cloud deploy step. [Multi-platform Docker builds](https://docs.docker.com/build/building/multi-platform/)

## Backups and restores

Target a daily encrypted logical backup and one before each release. A proposed 30-day retention and 24-hour point-in-time recovery objective need owner approval and a scheduled policy before participants are admitted. Use a separate account or storage boundary for backups, encrypt before transfer, keep keys separately, and record the success timestamp. The example uses a preconfigured `age` recipient and keeps plaintext off disk. Treat the credential needed to decrypt OAuth records as a separate recovery item. Redis stores pending work and is not the source of record.

```bash
set -o pipefail
umask 077
backup="nextmove-$(date -u +%F).dump.age"
deploy/ops.sh backup | age -r "$NEXTMOVE_BACKUP_RECIPIENT" -o "${backup}.tmp" && \
  mv "${backup}.tmp" "$backup"
# Use a fresh database on a private drill stack.
age -d -i "$NEXTMOVE_BACKUP_IDENTITY" "$backup" | deploy/ops.sh restore-drill nextmove_restore_drill
```

The restore helper refuses the application database name and lets PostgreSQL reject an existing drill name. It uses one transaction and prints schema revision and profile count. Check role permissions and application reads on the restored copy before considering recovery verified. A drill does not redirect production traffic. Before recovered data can serve traffic, reconcile deletion requests made since the restored backup with a restricted deletion record held outside the backup. Use a separate restore stack with options for disabled jobs and a fresh session key. Automatic backup shipping, retention enforcement, deletion reconciliation and alert delivery require operator setup. The local drill used a raw dump of synthetic data in a private directory to validate PostgreSQL tools.

## Monitoring, errors and cost controls

`deploy/ops.sh status` checks the local web and API and displays container health and aggregate application status. `deploy/ops.sh errors 24h` extracts recent correlated API failures and worker error summaries. Set an external monitor on the host or approved infrastructure to watch web/API readiness, worker health, Beat tick delay, disk, backup age and repeat 5xx failures. Correlate API and agent activity with the request and run IDs in the existing structured logs. Docker's local log driver rotates bounded files. Remote error tracking and notification delivery are not integrated.

Default limits are 60 API requests per account per minute and 1,200 per peer per minute in deployment because the BFF shares a backend peer address. The PostgreSQL fixed-window counters also enforce UTC-day limits of five agent attempts, five PDF upload attempts, two exports and five feedback writes per account. A 429 includes `Retry-After`. Quota is charged before expensive work; retries or rejected data after charging can use a slot. The agent's per-turn model, time and token bounds still apply. Turn limits are local to each API process and quotas are shared through PostgreSQL. A provider-wide spending cap and aggregate tenant monitoring are separate launch gates if hosted usage is enabled.

## Data rights and feedback

**Settings → Privacy** provides an owner-scoped NDJSON export, explicit typed account deletion and voluntary feedback. Export contains extracted document data, evidence, applications, agent activity and owned preferences. It omits access tokens, secret material and original PDFs, which the product does not retain. The final completion record distinguishes a complete stream. Account deletion blocks on active grants and in-flight work, then removes the live account, its personal records and access tokens. Employer submissions and external Google records have their own lifecycle. Backups age out separately. Keep a participant contact for rights requests and an accessible grievance channel.

Measure feedback weekly from consenting participants. Use the last seven days as the question window. Record estimated minutes saved, count of otherwise-missed roles, relevance and recommendation satisfaction on a five-point scale, application preparation outcome, optional interview outcome, intent to continue, and willingness to pay. Each account may change its latest response. Operator reporting shows denominators and suppresses field aggregates below five answers. Ratings are self-reported, and respondents can skip any question. Store no employer, application or interview details in the feedback questionnaire.

```sh
docker compose -p "$NEXTMOVE_DEPLOY_PROJECT" -f deploy/compose.yaml exec -T api \
  python /app/boot.py python -m nextmove_ai.api.beta summary
```

Use cohort summaries to identify improvements and interview volunteers through a separate consent process. Establish sampling, feedback success thresholds and the operator's contact before recruitment. [API contract](api.md) · [Previous engineering evaluation](phase13-evaluation.md) · [Deployment readiness](deployment-readiness.md)
