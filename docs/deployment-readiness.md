# Phase 14 deployment readiness

[Phase 19 engineering evidence and current release decision](phase19-production-engineering.md) · [Current approval checklist](release-gates.md)

The follow-up checkout includes a separate PostgreSQL clearance candidate and a patched browser image. Those candidates passed ARM64 and AMD64 high/critical scans and an encrypted local recovery drill. The table below preserves the original Phase 14 results. The current approvals, remaining image gates, and outreach drafts are in the [release clearance record](release-clearance.md).

**Decision on 9 December 2026 IST:** Local staging is verified. The release remains on hold for container advisories, provider terms and integration clearances, and operational verification in the chosen environment. No public endpoint, paid VM, storage, domain, registry or hosted model service was provisioned.

## Implemented and verified locally

| Area | Evidence |
| --- | --- |
| Compose stack | PostgreSQL, authenticated Redis, one-shot migrations, FastAPI, Next.js, Celery worker and one Beat scheduler ran together on Apple Silicon. API, worker, datastore and web readiness passed. The migration reached revision 0009. Only the frontend publishes a loopback port. |
| Architecture | Linux ARM64 images ran in Docker Desktop. Linux AMD64 frontend and API images were built and smoke-tested under emulation. A native AMD64 cloud rollout and test under load remain pending. |
| Browser isolation | Non-root Chromium ran a synthetic form in the optional container with networking disabled. Browser application tests used local portals. Production submission remains manual on the employer website. |
| Tests and CI | 213 Python tests passed, including PostgreSQL and real Redis delivery. Four Vitest tests passed, and four production-container Playwright tests passed, including feedback, export and deletion with a disposable account. Type check, lint, the Next.js production build and workflow syntax validation passed. The workflow is present in the repository and has not been run by GitHub Actions. |
| Recovery | `pg_dump` and `pg_restore` restored a synthetic profile and revision 0009 into a separate database. Production backup encryption, off-host shipping, retention, alerting and recovery time remain unverified. |
| Account controls | The production frontend exercised voluntary feedback, NDJSON export and explicitly confirmed deletion. PostgreSQL tests assert owner isolation, quota responses and account-token invalidation. Initial release cohorts have zero measured participant feedback. |
| Observability | Local service status, token-safe structured request and agent events, per-worker outcomes and error lookup by request ID are operational. An external alert destination and host/SLO monitoring are launch work. |
| Release automation | CI installs locked dependencies, tests the stack, scans runtime Python and npm packages, and fails on high or critical findings in rebuilt Linux images. It publishes no artifacts or deployments. |

## Security evidence

The local Python runtime audit checked 92 distributions with zero reported advisories. The frontend lockfile audit reported no known vulnerabilities. Container scanning evaluates the packages inside each final image and has a different scope. Treat the remaining findings as a release gate and record vendor fixes or a reviewed, documented disposition before deploying. The earlier PDF parsing isolation, production egress, load testing and restore/deletion reconciliation items are still open. [Phase 13 security review](phase13-evaluation.md)

Trivy 0.69.3 reported the following package findings after applying available base-image upgrades and removing unused npm and Yarn from the web runtime. Counts are per image and can repeat the same advisory across packages or images.

| Image | Architecture | High | Critical |
| --- | --- | ---: | ---: |
| FastAPI and Celery | ARM64 and AMD64, per image | 47 | 0 |
| Next.js | ARM64 and AMD64, per image | 46 | 0 |
| Isolated browser | ARM64 | 86 | 1 |
| PostgreSQL and pgvector | ARM64 | 90 | 2 |
| Redis | ARM64 | 0 | 0 |

The critical entries were a libxml2 advisory in the browser and database images and a Go standard-library advisory in the database image's bundled `gosu`. The first scan also flagged Node package-manager dependencies and Redis base packages that cleared in the rebuilt images. The upgrade attempts and tests surfaced and corrected a Docker mount syntax error, a missing Playwright system library, and a restore helper that consumed its input during database creation. AMD64 browser, database and Redis image scans remain a requirement for the hosted CI run.

## Legal and integration gates

| Topic | Verified from published documentation | Condition before release |
| --- | --- | --- |
| Greenhouse data | The Job Board API documents public read endpoints for publishing company career pages and says requests may be rate-limited. The reviewed material does not establish a blanket licence for this product to republish descriptions or use them in its recommendations. [Job Board API](https://docs.greenhouse.io/job-board.html) | Record employer/provider permission and acceptable field scope, rate, retention, attribution and takedown handling. |
| Lever data | Lever documents that third parties may collect publicly published postings. That statement leaves downstream reuse, retention and employer content rights to be checked. [Postings API](https://github.com/lever/postings-api) | Document permitted downstream display and model uses for each included board. |
| Ashby data | The public posting API describes using an organization's published postings for its own careers page. The reviewed documentation leaves third-party republication rights unresolved. [Public Job Posting API](https://developers.ashbyhq.com/docs/public-job-posting-api) | Leave disabled for participant use until approved terms and employer scope are recorded. |
| Application automation | Greenhouse and Lever require a job-board API key to POST. Ashby requires `candidatesWrite`. The existence of hosted application forms does not establish permission for browser automation. [Greenhouse submission](https://docs.greenhouse.io/job-board.html#submit-an-application) · [Lever posting applications](https://github.com/lever/postings-api#apply-to-a-posting) · [Ashby submission](https://developers.ashbyhq.com/reference/applicationformsubmit) | Keep the original employer link and manual completion. Enable a real automation connector only after employer and platform permission and separate acceptance tests. |
| Google OAuth | Gmail read-only is a restricted scope. Google describes verification and possible security assessment for restricted data that is stored or transmitted server-side. The Calendar scope makes secondary calendars and manages events on them. [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes) · [Calendar scopes](https://developers.google.com/workspace/calendar/api/auth) · [Restricted scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification) | Keep Google grants unavailable in the baseline. Validate consent-screen status, Limited Use obligations and applicable assessment, then test grant and revocation with dedicated accounts. GitHub remains an opt-in, operator-run repository import. |
| Indian personal data | DPDP commencement is staged. The Gazette schedules Sections 11–17 and several core obligations for 18 months after the 13 November 2025 publication. The Rules also specify a phased timetable. [Act](https://www.meity.gov.in/static/uploads/2024/06/2bf1f0e9f04e6fb4f8fef35e82c42aa5.pdf) · [Commencement notification](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf) · [2025 Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf) | Review the applicable obligations for the actual launch date, data processing and any minors. Start with consenting adults. Approve the privacy notice, grievance contact, processor terms, retention, breach response and verified restoration/deletion procedure before onboarding. |

The bundle starts against a fresh empty catalogue. Periodic source collection is off. The operator must approve a source before importing data for participants. The baseline keeps hosted inference, Google and remote MCP disabled. Public site pages demonstrate the product with labelled examples.

## Release order

1. Triage remaining image advisories for the exact AMD64 release and database/queue images. Review upload isolation, egress/ingress settings and test TLS configuration on an approved staging host.
2. Approve provider terms and a minimal source allowlist, privacy and operational owners, encrypted backups, a retention policy and a tested recovery and deletion process.
3. Provision only the agreed infrastructure after approval and run CI on the committed revision. Exercise native AMD64 staging and verify alert delivery. Begin with a small adult cohort and operator-issued tokens.
4. Review weekly feedback denominators and outcomes. Decide separately whether usage justifies hosted inference, broader sources or integrations.

[Local run and operator guide](deployment.md) · [API and usage quotas](api.md) · [Testing](developer-guide.md#run-checks) · [MCP configuration](developer-guide.md#connect-a-local-ai-client-with-mcp)
