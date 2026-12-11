#!/usr/bin/env bash
# Uses disposable accounts and fixture data. Run only against an isolated stage.
set -euo pipefail
project="${NEXTMOVE_DEPLOY_PROJECT:?Set the disposable staging project}"
if [[ ! "$project" =~ (^|[-_])(verify|test|stage|ci)([-_]|$) ]]; then
  echo "Use a separately named test/stage/verify/ci project." >&2
  exit 2
fi
cd "$(dirname "${BASH_SOURCE[0]}")/.."
stack=(docker compose -p "$project" -f deploy/compose.yaml)
if [[ -n "${NEXTMOVE_COMPOSE_OVERRIDE:-}" ]]; then stack+=(-f "$NEXTMOVE_COMPOSE_OVERRIDE"); fi
fixture() { "${stack[@]}" exec -T api python /app/boot.py python - < evaluation/phase19_seed.py; }
field() { python3 -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }
primary="$(fixture)"
export NEXTMOVE_TEST_TOKEN="$(field token <<<"$primary")"
export NEXTMOVE_TEST_PHASE17_OPPORTUNITY="$(field id <<<"$primary")"
export NEXTMOVE_TEST_PHASE17_TOKEN="$(fixture | field token)"
export NEXTMOVE_TEST_LOCAL_AGENT_TOKEN="$(fixture | field token)"
export NEXTMOVE_TEST_BETA_TOKEN="$(fixture | field token)"
export NEXTMOVE_TEST_PHASE18_CODE="$("${stack[@]}" exec -T api python /app/boot.py python - <evaluation/phase19_email_fixture.py)"
export NEXTMOVE_TEST_LOCAL_AGENT=1
for key in NEXTMOVE_TEST_TOKEN NEXTMOVE_TEST_PHASE17_TOKEN NEXTMOVE_TEST_LOCAL_AGENT_TOKEN NEXTMOVE_TEST_BETA_TOKEN NEXTMOVE_TEST_PHASE18_CODE; do
  if [[ "${GITHUB_ACTIONS:-}" == true ]]; then printf '::add-mask::%s\n' "${!key}"; fi
done
temp="$(mktemp -d)"
trap 'rm -rf "$temp"' EXIT
export NEXTMOVE_TEST_PDF="$temp/synthetic.pdf"
"${stack[@]}" exec -T api python -c '
import sys
from io import BytesIO
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, DecodedStreamObject, NameObject
writer = PdfWriter()
page = writer.add_blank_page(500, 500)
font = DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
stream = DecodedStreamObject()
stream.set_data(b"BT /F1 12 Tf 20 400 Td (Synthetic Candidate. Skills: Python, SQL) Tj ET")
page[NameObject("/Contents")] = writer._add_object(stream)
output = BytesIO()
writer.write(output)
sys.stdout.buffer.write(output.getvalue())
' >"$NEXTMOVE_TEST_PDF"
export NEXTMOVE_TEST_WEB_URL="${NEXTMOVE_TEST_WEB_URL:-http://127.0.0.1:${NEXTMOVE_WEB_PORT:-3100}}"
cd apps/web
pnpm exec playwright test site.spec.ts workspace.spec.ts beta.spec.ts
