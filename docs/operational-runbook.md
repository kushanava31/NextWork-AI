# NextWork operational runbook

## Local staging and release promotion

Choose a new Compose project, empty volume, private secrets directory and free loopback port. Use a fixture-only board, synthetic PDFs and test accounts. Use local agent mode unless an approved test provider with separate credentials is available.

```sh
export NEXTMOVE_DEPLOY_PROJECT=nextwork-phase19-verify
export NEXTMOVE_COMPOSE_OVERRIDE=deploy/compose.clearance.yaml
export NEXTMOVE_SECRETS_DIR=/absolute/path/to/new-phase19-secrets
export NEXTMOVE_WEB_PORT=3130 NEXTMOVE_SITE_URL=http://127.0.0.1:3130
deploy/init-secrets.sh "$NEXTMOVE_SECRETS_DIR"
docker compose -p "$NEXTMOVE_DEPLOY_PROJECT" -f deploy/compose.yaml \
  -f "$NEXTMOVE_COMPOSE_OVERRIDE" up -d --build --wait
deploy/ops.sh status
deploy/ops.sh metrics
deploy/workspace-smoke.sh
```

The full browser suite used a staging-only `NEXTMOVE_API_USER_LIMIT=300`. The larger upload-error matrix used `NEXTMOVE_BETA_DAILY_UPLOADS=20`. Keep development and staging credentials separate from hosting. Before a release, freeze the candidate, verify signed or otherwise authenticated digest provenance, run native AMD64 CI on that revision and require passing checks. Record migrations and health before promotion. Run the migration singleton before admitting traffic. For rollback, route to maintenance, restore last approved image digests if they support the current revision, or restore into a separate quarantined database. Never downgrade the serving schema to roll back an incompatible data change without a checked recovery plan.

## Backups and quarantine

Install a verified `age` binary on the operator host. Keep the private recovery key offline with a separate custodian. Configure `NEXTMOVE_BACKUP_RECIPIENT` with its public key and `NEXTMOVE_BACKUP_DIR` with a private directory. Schedule `deploy/backup-job.sh full` nightly and `deploy/backup-job.sh checkpoint` every five minutes on Linux with `flock`. Schedule full and checkpoint jobs in separate minute slots. For approved off-host object storage, configure `NEXTMOVE_BACKUP_S3_PREFIX` and an AWS CLI identity scoped to writing the approved encrypted objects. Configure deletion and audit policies separately on that storage. Review local rotation and object-store lifecycle settings together. Alert on a failed job, last verified daily backup older than 26 hours or erasure checkpoint older than 10 minutes. Run a key recovery and restore exercise before cohort launch and after material changes.

```sh
deploy/ops.sh backup-encrypted /private/stage/database.age
deploy/ops.sh deletion-checkpoint /private/stage/deletions.age
age -d -i /offline/recovery.agekey /private/stage/database.age | \
  deploy/ops.sh restore-drill nextmove_restore_rehearsal
age -d -i /offline/recovery.agekey /private/stage/deletions.age | \
  deploy/ops.sh reconcile-deletions nextmove_restore_rehearsal
```

Use a new non-serving PostgreSQL instance for a production recovery, with distinct credentials and no external traffic. Apply needed migrations before reconciliation using an approved candidate. Use only the latest trusted checkpoint taken after the serving write fence. If that checkpoint is missing, keep the recovered account data quarantined until the privacy owner resolves missing erasures. Validate revision, data counts, pgvector, deleted-user absence, owner-scoped export, no prior bearer sessions, no credentials, and source permissions. The restore database immediately revokes application-role connectivity. Administrative reconciling uses a short-lived container and cannot target a normal database name. Reissue credentials, reevaluate listing rights, and approve connectivity in a separate reviewed promotion step. The original raw `backup` pipe is for isolated compatibility drills. Use encrypted backups for operations.

Planning targets are daily database RPO ≤24 hours and recovery RTO ≤2 hours, plus a five-minute erasure checkpoint interval. These targets are provisional. Full host loss, restoration from approved off-host storage and orphaned-key scenarios remain release gates.

## Monitoring and worker operations

Schedule `deploy/check-health.sh` in a private operator monitor and send failures to a named on-call contact. It tracks PostgreSQL pressure, Redis depth, overdue tasks, ingestion and workflow failures, agent failures and incomplete token totals. Run `deploy/ops.sh errors 1h` for bounded structured request logs. Route codes and durations can feed an operator log collector. Configure external synthetic uptime, HTTP failure-rate and latency alerts against the approved environment. Check CPU/memory with `docker stats`, browser smoke on build, and provider cost from the provider's dashboard when enabled. The local deployment does not send telemetry off-host.

Run one Beat instance. A PostgreSQL advisory lock serializes dispatch while durable slot keys prevent duplicate work. Leases expire after interrupted workers and recover under capped attempts. Terminal failed rows are the review queue. Investigate their redacted error codes and provider outcomes before authorizing a retry. An unknown application outcome always requires manual reconciliation. [Incident response](incident-response.md)
