#!/usr/bin/env bash
# Scan tracked and non-ignored release files using a private temporary snapshot.
# Scanner output can contain matched material, so report only counts.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
snapshot="$(mktemp -d)"
trap 'rm -rf "$snapshot"' EXIT
git ls-files --cached --others --exclude-standard -z | python3 -c '
import os, shutil, sys
from pathlib import Path
root = Path(sys.argv[1])
for entry in set(sys.stdin.buffer.read().split(b"\0")) - {b""}:
    source = Path(os.fsdecode(entry))
    if source.is_symlink() or not source.is_file():
        continue
    target = root / source
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
' "$snapshot"
docker run --rm --network none -v "$snapshot:/release:ro" \
  aquasec/trivy:0.69.3@sha256:bcc376de8d77cfe086a917230e818dc9f8528e3c852f7b1aff648949b6258d1c \
  fs --scanners secret --format json /release | python3 -c '
import json, sys
report = json.load(sys.stdin)
count = sum(len(item.get("Secrets", [])) for item in report.get("Results", []))
print(f"Secret scanner findings: {count}")
raise SystemExit(bool(count))
'
