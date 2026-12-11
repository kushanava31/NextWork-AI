#!/usr/bin/env bash
# Set NEXTMOVE_SECRETS_DIR and choose the intended Compose project first.
set -euo pipefail
compose_file="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/compose.yaml"
project="${NEXTMOVE_DEPLOY_PROJECT:-nextmove-beta}"
compose=(docker compose -p "$project" -f "$compose_file")
if [[ -n "${NEXTMOVE_COMPOSE_OVERRIDE:-}" ]]; then
  compose+=(-f "$NEXTMOVE_COMPOSE_OVERRIDE")
fi

require_restore_name() {
  if [[ ! "$1" =~ ^nextmove_restore_[a-z0-9_]{1,35}$ ]]; then
    echo "Supply a quarantined nextmove_restore_* database name." >&2
    exit 2
  fi
}

encrypted_copy() {
  local output="$1" temp
  shift
  umask 077
  temp="$(mktemp "${output}.tmp.XXXXXX")"
  if "$@" | age -r "${NEXTMOVE_BACKUP_RECIPIENT:?Set an age public recipient}" >"$temp" &&
     ln "$temp" "$output"; then
    rm -f "$temp"
  else
    rm -f "$temp"
    return 1
  fi
}

checkpoint() {
  "${compose[@]}" exec -T api python /app/boot.py python -m nextmove_ai.api.recovery checkpoint
}

case "${1:-}" in
  backup)
    "${compose[@]}" exec -T postgres pg_dump -U nextmove_admin -d nextmove -Fc
    ;;
  backup-encrypted)
    encrypted_copy "${2:?Supply a new output path}" "${compose[@]}" exec -T postgres \
      pg_dump -U nextmove_admin -d nextmove -Fc
    ;;
  deletion-checkpoint)
    encrypted_copy "${2:?Supply a new output path}" checkpoint
    ;;
  restore-drill)
    target="${2:-}"
    require_restore_name "$target"
    "${compose[@]}" exec -T postgres createdb -U nextmove_admin -O nextmove_admin "$target" </dev/null
    "${compose[@]}" exec -T postgres psql -U nextmove_admin -d postgres -v ON_ERROR_STOP=1 \
      -c "REVOKE CONNECT ON DATABASE $target FROM PUBLIC, nextmove;" </dev/null
    "${compose[@]}" exec -T postgres pg_restore -U nextmove_admin --exit-on-error --single-transaction -d "$target"
    "${compose[@]}" exec -T postgres psql -U nextmove_admin -d "$target" -v ON_ERROR_STOP=1 \
      -c 'SELECT version_num FROM alembic_version;' \
      -c 'SELECT count(*) AS profiles FROM profiles;' </dev/null
    ;;
  restore-quarantine)
    target="${2:-}"
    require_restore_name "$target"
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
  reconcile-deletions)
    target="${2:-}"
    require_restore_name "$target"
    # The app role cannot connect to the restore. Mount admin credentials for
    # this disposable container only and keep the database off serving routes.
    "${compose[@]}" run --no-deps --rm -T \
      -v "${NEXTMOVE_SECRETS_DIR:?}/postgres_admin:/run/secrets/restore_admin:ro" \
      -e NEXTMOVE_DATABASE_NAME="$target" -e NEXTMOVE_DATABASE_USER=nextmove_admin \
      -e NEXTMOVE_POSTGRES_PASSWORD_FILE=/run/secrets/restore_admin \
      migrate python -m nextmove_ai.api.recovery reconcile
    "$0" restore-quarantine "$target"
    ;;
  metrics)
    "${compose[@]}" exec -T api python /app/boot.py python -m nextmove_ai.api.ops_metrics
    "${compose[@]}" exec -T redis sh -c \
      'export REDISCLI_AUTH=$(awk "/^requirepass / {print \$2}" /run/secrets/redis_config); printf "{\"queue_depth\":%s}\n" "$(redis-cli LLEN nextmove)"'
    ;;
  status)
    "${compose[@]}" ps --all
    for service in postgres redis api web worker pdf-worker; do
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
    echo "Usage: deploy/ops.sh {backup|backup-encrypted NEW_FILE|deletion-checkpoint NEW_FILE|restore-drill NEW_DB|reconcile-deletions RESTORED_DB|restore-quarantine RESTORED_DB|status|metrics|errors [LOOKBACK]}" >&2
    exit 2
    ;;
esac
