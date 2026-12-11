#!/usr/bin/env bash
# Full, unsuppressed image scans and SBOMs for the supplied local image IDs.
set -euo pipefail
output=${1:?Supply a report directory}
shift
mkdir -p "$output"
output="$(cd "$output" && pwd)"
cache="${NEXTMOVE_TRIVY_CACHE:-$output/cache}"
mkdir -p "$cache"
cache="$(cd "$cache" && pwd)"
scanner=aquasec/trivy:0.69.3@sha256:bcc376de8d77cfe086a917230e818dc9f8528e3c852f7b1aff648949b6258d1c
trivy=(docker run --rm -v "$cache:/root/.cache/trivy" "$scanner")
"${trivy[@]}" image --download-db-only
cp "$cache/db/metadata.json" "$output/trivy-db.json"
archive="$(mktemp -d)"
trap 'rm -f "$archive/image.tar"; rmdir "$archive"' EXIT
if (( $# == 0 )); then
  set -- nextmove-backend:beta nextmove-web:clearance nextmove-browser:clearance \
    nextmove-postgres:clearance nextmove-redis:beta nextmove-pdf:beta
fi
status=0
printf 'image\timage_id\tplatform\thigh\tcritical\n' >"$output/summary.tsv"
for image in "$@"; do
  name="${image//[:\/]/-}"
  platform="$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image")"
  identity="$(docker image inspect --format '{{.Id}}' "$image")"
  docker save -o "$archive/image.tar" "$identity"
  scan=(docker run --rm --network none -v "$cache:/root/.cache/trivy"
    -v "$archive/image.tar:/scan/image.tar:ro" "$scanner" image
    --offline-scan --skip-db-update --input /scan/image.tar)
  "${scan[@]}" --scanners vuln --format json >"$output/$name.vulnerabilities.json"
  "${scan[@]}" --format cyclonedx >"$output/$name.cdx.json"
  if ! python3 - "$output/$name.vulnerabilities.json" "$image" "$identity" "$platform" >>"$output/summary.tsv" <<'PY'
import json
import sys
from collections import Counter

with open(sys.argv[1]) as report:
    results = json.load(report).get("Results", [])
counts = Counter(
    item["Severity"]
    for result in results
    for item in result.get("Vulnerabilities", [])
)
print(*sys.argv[2:], counts["HIGH"], counts["CRITICAL"], sep="\t")
raise SystemExit(bool(counts["HIGH"] or counts["CRITICAL"] or not results))
PY
  then status=1; fi
done
cat "$output/summary.tsv"
exit "$status"
