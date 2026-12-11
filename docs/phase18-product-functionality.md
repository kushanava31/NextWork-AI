# Phase 18 product functionality

Phase 18 adds an invite-based browser sign-in, owner-scoped workspace state, dedicated opportunity categories, a private calendar, résumé versions, interview practice, recruiter drafts and permission-gated provider connection paths. The existing Next.js frontend, FastAPI services, PostgreSQL, Celery, read-only MCP and manual employer application flow remain the foundation.

## Feature matrix

| Feature | Status | Boundaries |
| --- | --- | --- |
| Email registration and verification, sign-in, recovery, consent, protected routes, expiry and revocation | Implemented but integration-blocked | Local authentication fixtures exercise the email-link and database flows. Production email requires a configured TLS relay and sender approval. |
| Workspace preferences, account bookmarks, search and onboarding, learning milestones and application filtering | Implemented and verified | Explicit device import validates URLs and owner scope. Existing account values take precedence. Progress covers the existing milestone and onboarding interactions. |
| Opportunity pages and programme details | Implemented and verified | Cached ATS and licensed organizer sources use separate repositories. Schedule, details and compensation fields require their granted scopes. The empty UI reflects actual coverage. |
| Browser Gmail and Google Calendar connectors | Implemented but integration-blocked | PKCE, state, identity, encrypted credentials and revocation use provider fixtures. Production verification requires authorized Google credentials and the actual HTTPS domain. A label applies to processing only. |
| Recruitment email intelligence | Implemented but integration-blocked | Classifies limited metadata, suggests applicable applications and requires review for linkage. Full message bodies, inferred dates and verified speaker identity are outside this flow. |
| Private calendar and published programme deadlines | Implemented and verified | Personal events are dated in India time and have confirmed/tentative labels. Published date-only deadlines keep their original date precision. Automatic calendar extraction of email events is planned. |
| GitHub import | Implemented but integration-blocked | Uses a per-request, one-repository read credential. Persistent GitHub App, automatic refresh and repository picker are planned. |
| Résumé originals, editable versions and export | Implemented and verified | Original downloads and signed-in version editing use a separate draft. The export uses the browser print dialog. Applications track the selected original document identity. Older uploads can be re-uploaded to retain the original file. |
| Interview and recruiter drafts | Implemented and verified | Listing-backed practice, a checklist and saved answers, plus user-editable draft messages for recorded applications. Company-specific interview verification and coached scoring are planned. No automated sending. |
| Employer application workflow | Manual fallback | Original employer links, approved profile evidence, selected original PDFs and applicant-reported status. |
| Form automation and submission | Fixture-only | The isolated mock portal verifies the existing approval and submission state machine. |
| Browser companion and authorized real adapters | Planned | Requires employer and platform grants, distribution review and a user-visible workflow. |
| Notifications | Implemented and verified | Existing scheduled briefs, confirmed personal calendar reminders and recruitment signals use account preferences. In-app quiet hours defer visibility, with mute and important-only modes. Additional per-category cadence and new-source coverage notices are planned. |

## Operation

Migration `0014` adds identity and invite tables, an account workspace table, optional original resume bytes and delayed notification visibility. Existing accounts and earlier uploads remain readable. The account export includes editable workspace data. Original PDFs use a separate authenticated download to keep personal binary data out of the NDJSON export. Production storage and backups must apply the release privacy and recovery policy.

Use the existing local development and private Compose instructions. Keep participant registration invite-only. To set an invitation in a local development checkout with the database env loaded, run `uv run --locked --extra api --env-file .env python -m nextmove_ai.api.email_auth someone@example.com`. The real email relay, Google and GitHub availability switches need explicit configuration. [Authentication](authentication-architecture.md) · [Integration requirements](integration-permissions.md) · [Application capabilities](application-capability-matrix.md) · [Release approval packet](phase15-approvals.md)

## Verification

The backend suite passed **245 tests** against disposable PostgreSQL schemas and local Redis. Frontend lint and type checks passed, with **4 Vitest tests passing**. Playwright against the rebuilt loopback Docker stack reported **8 passed and 1 skipped**. The skipped test requires a separate scripted-reasoner fixture. Migration `0014`, FastAPI, Next.js, PostgreSQL, Redis and the local worker/scheduler started successfully.

The browser suite exercised one-use email confirmation with a seeded challenge, profile onboarding, private calendar and résumé persistence, discovery routes, saved opportunities, session revocation and manual application review. Backend tests exercised email delivery through a fake inbox and Google through simulated provider responses. This records local behavior without implying live provider approval.
