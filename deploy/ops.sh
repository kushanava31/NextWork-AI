#!/usr/bin/env bash
# Set NEXTMOVE_SECRETS_DIR and choose the intended Compose project first.
set -euo pipefail
compose_file="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/compose.yaml"
project="${NEXTMOVE_DEPLOY_PROJECT:-nextmove-beta}"
compose=(docker compose -p "$project" -f "$compose_file")
if [[ -n "${NEXTMOVE_COMPOSE_OVERRIDE:-}" ]]; then
  compose+=(-f "$NEXTMOVE_COMPOSE_OVERRIDE")
fi

case "${1:-}" in
  backup)
    "${compose[@]}" exec -T postgres pg_dump -U nextmove_admin -d nextmove -Fc
    ;;
  restore-drill)
    target="${2:-}"
    if [[ ! "$target" =~ ^nextmove_restore_[a-z0-9_]{1,35}$ ]]; then
      echo "Supply the name of a new nextmove_restore_* database." >&2
      exit 2
    fi
    "${compose[@]}" exec -T postgres createdb -U nextmove_admin -O nextmove "$target" </dev/null
    "${compose[@]}" exec -T postgres pg_restore -U nextmove_admin --exit-on-error --single-transaction -d "$target"
    "${compose[@]}" exec -T postgres psql -U nextmove_admin -d "$target" -v ON_ERROR_STOP=1 \
      -c 'SELECT version_num FROM alembic_version;' \
      -c 'SELECT count(*) AS profiles FROM profiles;' </dev/null
    ;;
  restore-quarantine)
    target="${2:-}"
    if [[ ! "$target" =~ ^nextmove_restore_[a-z0-9_]{1,35}$ ]]; then
      echo "Supply a disposable restored nextmove_restore_* database." >&2
      exit 2
    fi
    # Never execute this against the serving database. A restored snapshot
    # predates withdrawals and token revocations and must remain offline.
    "${compose[@]}" exec -T postgres psql -U nextmove_admin -d "$target" -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
UPDATE source_permissions
SET status = 'permission_pending',
    policy = jsonb_set(policy, '{status}', '"permission_pending"'::jsonb),
    updated_at = now()
WHERE status = 'authorized';
DELETE FROM api_access_tokens;
SELECT count(*) AS effective_grants FROM source_permissions WHERE status = 'authorized';
SELECT count(*) AS reusable_bearer_tokens FROM api_access_tokens;
COMMIT;
SQL
    ;;
  status)
    "${compose[@]}" ps --all
    for service in postgres redis api web worker; do
      container="$("${compose[@]}" ps -q "$service")"
      if [[ -z "$container" || "$(docker inspect -f '{{.State.Health.Status}}' "$container")" != healthy ]]; then
        echo "Service is unhealthy: $service" >&2
        exit 1
      fi
    done
    if [[ -z "$("${compose[@]}" ps --status running -q beat)" ]]; then
      echo "Scheduler is not running." >&2
      exit 1
    fi
    curl -fsS --max-time 5 "http://127.0.0.1:${NEXTMOVE_WEB_PORT:-3100}/" > /dev/null
    "${compose[@]}" exec -T api python -c \
      "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8000/health/ready', timeout=3).read().decode())"
    "${compose[@]}" exec -T api python /app/boot.py python -m nextmove_ai.api.beta summary
    ;;
  errors)
    # Structured API events and scrubbed worker status. No payload exports.
    "${compose[@]}" logs --no-color --since "${2:-24h}" api worker beat | \
      awk '/"event":"(request_failed|dependency_unavailable|agent_interrupted)"/ || /workflow=.*(status=failed|error=)/ || /"status":5[0-9][0-9],/'
    ;;
  *)
    echo "Usage: deploy/ops.sh {backup|restore-drill NEW_DB|restore-quarantine RESTORED_DB|status|errors [LOOKBACK]}" >&2
    exit 2
    ;;
esac
