#!/usr/bin/env bash
# Run from a private operator monitor. Emits aggregate JSON and exits nonzero
# when a threshold is breached. Route failures to an approved on-call channel.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
"$here/ops.sh" metrics | python3 -c '
import json
import sys

db, broker = (json.loads(line) for line in sys.stdin if line.strip())
alerts = []
if db["database_sessions"] >= 0.8 * db["database_connection_limit"]:
    alerts.append("database_connection_pressure")
if broker["queue_depth"] > 20 or db["oldest_overdue_task_seconds"] > 300:
    alerts.append("queue_backlog")
if db["ingestion_24h"].get("failed", 0) >= 3:
    alerts.append("source_ingestion_failures")
if db["task_status_24h"].get("failed", 0) >= 3:
    alerts.append("terminal_workflow_failures")
if db["agent_runs_24h"].get("failed", 0) >= 3:
    alerts.append("agent_failures")
if db["agent_incomplete_usage_24h"]:
    alerts.append("agent_usage_incomplete")
print(json.dumps(db | broker | {"alerts": alerts}))
raise SystemExit(bool(alerts))
'
