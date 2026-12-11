#!/usr/bin/env bash
# Run from an operator-owned scheduler with a private directory and an age recipient.
# If an approved object-store prefix is configured, AWS CLI uses its own scoped identity.
set -euo pipefail
umask 077
root="${NEXTMOVE_BACKUP_DIR:?Set a private, dedicated backup directory}"
[[ -d "$root" && -w "$root" ]]
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
(
  flock -n 9
  case "${1:-}" in
    full)
      "$here/ops.sh" backup-encrypted "$root/database-$stamp.age"
      if [[ -n "${NEXTMOVE_BACKUP_S3_PREFIX:-}" ]]; then
        aws s3 cp "$root/database-$stamp.age" "${NEXTMOVE_BACKUP_S3_PREFIX%/}/database-$stamp.age" --only-show-errors
      fi
      ;;
    *)
      if [[ "${1:-}" != checkpoint ]]; then
        echo "Usage: backup-job.sh full|checkpoint" >&2
        exit 2
      fi
      ;;
  esac
  "$here/ops.sh" deletion-checkpoint "$root/deletions-$stamp.age"
  if [[ -n "${NEXTMOVE_BACKUP_S3_PREFIX:-}" ]]; then
    aws s3 cp "$root/deletions-$stamp.age" "${NEXTMOVE_BACKUP_S3_PREFIX%/}/deletions-$stamp.age" --only-show-errors
  fi
  find "$root" -maxdepth 1 -type f \( -name 'database-*.age' -o -name 'deletions-*.age' \) -mtime +14 -delete
  printf '{"event":"backup_completed","mode":"%s","utc":"%s"}\n' "$1" "$stamp"
) 9>"$root/.backup.lock"
