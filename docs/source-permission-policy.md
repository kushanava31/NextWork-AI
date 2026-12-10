# Source permission policy

Source verification records technical and employer evidence. It never grants use. Only named operators can enter a decision with an authenticated account and a written approval reference. Store the written agreement in the private operator records. Record its reference, use scope, expiry, minimum refresh interval, retention and takedown contact in NextWork. Do not commit private agreements or credentials.

## State and request boundaries

- **Pending verification** means an official link or approved page inspection produced a candidate. Documented API validation checks the first response page and records its shape, observed count and endpoint. The validator runs only when the seed records scope to contact the ATS. An empty first page stays inconclusive. Its result leaves the candidate inactive.
- **Verified** means a candidate has official-link evidence and passed the technical check. The separate permission stays pending until a decision is recorded.
- **Authorized** requires verification, written approval, an expiry, catalogue-display rights and a takedown reference. Participant Compose also requires explicit commercial-display scope. The prototype uses a fixed base grant covering employer, title, original URLs, location, ATS identity, observed timestamps and derived classifications from these fields. Do not approve a source whose agreement permits fewer base fields.
- **Restricted, disabled and revoked** block ATS validation, ingestion and catalogue visibility. An operator may explicitly reopen verification with a written reference. This records `permission_pending` and leaves ingestion disabled. Expiry blocks search immediately. A failed technical check or partial ingestion changes the health evidence and does not revoke rights or count as a missing listing.

## Field and retention handling

Additional fields are opt-in. Supported options are description, compensation, eligibility and published date. An unstructured description must be cleared as a whole. If an agreement restricts material embedded in descriptions, leave the description unchecked. No raw ATS body is retained for managed listings. Managed imports skip additional optional detail requests. All grants assume storage of the approved fields until the earlier of the per-record retention cutoff or grant expiry. The retention window rolls from a successful observation.

Description display and local indexing are separate controls. Display-only descriptions are available on detail reads. Discovery search indexes title and employer. Ranking, skill gap processing and full-text or vector indexing only receive description text if local processing is authorized. Hosted agent reasoning and hosted RAG composition are blocked in strict mode. Employer application submission remains manual.

A permission change transaction removes the affected attributions, stored checks, derived indexes and cached recommendations before storing the new decision. Other allowed attributions survive and can supply the canonical record. Explicitly approved imports can rebuild records after the refresh window. Hourly retention maintenance performs physical removal for expired attributions. Participant reads check validity even if that task is delayed. Owner-scoped application history may retain the metadata the person acted on. Backups and prior exported copies require the operator’s deletion and restore procedures. A source takedown does not recall copies already shared outside the service.

## Operator setup

Set `NEXTMOVE_SOURCE_OPERATOR_IDS` to the comma-separated existing user UUIDs permitted to operate the registry. Recreate the API service to apply the environment change. An ordinary authenticated account receives HTTP 403, even if it opens `/app/source-admin` directly. Operators should use that route to review evidence, authorizations, health and coverage. Use the CLI to record reviewed links, inspect approved domains and run network validation. A validated directory file confers no new catalogue permissions.

The migration does not delete or auto-authorize existing records. The participant Compose profile hides legacy unmanaged rows. Standalone developers may still use the legacy discovery CLI for sources they have permission to inspect; that workflow has no participant-facing rights. Keep public serving in the strict Compose environment.

Official organizer notices use the same decision boundary, through separate programme storage. Organizer review does not authorize intake. The base bundle includes the organizer, title, category, stated geographic information, original announcement/application links, and evidence timestamps. Optional programme rights control eligibility, dates and duration, and stages. No programme descriptions or raw announcements are stored. Approval is enforced even on a standalone local process. Revocation removes the managed records. Expiry hides them before scheduled removal.

Before exposing a restored copy, run `deploy/ops.sh restore-quarantine nextmove_restore_<name>` on the isolated drill database. The command invalidates restored bearer tokens and resets source grants to pending. Compare against the authoritative private clearance and deletion records, reconcile data and integrations, then reissue only current permissions and tokens. Never point a serving stack at an unreconciled restore. [Approval and recovery packet](phase15-approvals.md)
