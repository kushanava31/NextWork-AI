# Phase 15 approval and release packet

Prepared 10 December 2026 IST. **Release decision: hold participant onboarding.** Local verification, public provider documentation and an approval entered in a fixture are distinct from written permission and production acceptance. Keep external email, calendar, hosted model inference, real application automation and remote MCP disabled for the minimal pilot.

## Before inviting participants

| Approval or sign-off | Who must give it | Exact evidence to obtain |
| --- | --- | --- |
| One employer ATS board | An authorized representative of that employer, normally Recruiting Operations or Legal. Get the ATS provider's approval too if its agreement reserves those rights. | The legal parties; exact employer, provider, tenant, official career URL and read endpoint; written permission to perform a first API check and repeat collection; audience and geography; internal search/recommendation uses; commercial participant display rights; approved fields; attribution and original links; minimum refresh interval; maximum retention and deletion/takedown SLA; expiry date; removal contact and applicable restrictions. |
| One research, university, hackathon or fellowship programme source, if included | The organizer's authorized programme or legal owner. Get an upstream licensor's sign-off if the organizer cannot grant rights to copied material. | An exact organizer domain and announcement URLs or approved export; the rights to ingest, store and show the base programme fields; separate permission for eligibility, deadlines and duration, and application stages where desired; original source and application links; scope, refresh, retention, expiry and takedown contact. |
| Privacy and operating policy | The named NextWork operator and a privacy reviewer qualified to assess the planned Indian launch. | Document the legal operator, participant audience and notice, grievance/support contact, purposes and data inventory, which parties process data and under what terms, participant access/correction/export/deletion, retention, incident procedure and an adult-only pilot process. Obtain launch-date legal advice for applicable DPDP and other obligations. No generic government API approval is implied by this checklist. [MeitY rules and enforcement timeline](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025%3B) |
| Security release decision | A named release/security reviewer with authority to stop rollout. | Review the final image digests on the actual deployment architecture. Patch high/critical findings or record one time-limited, evidence-backed disposition per accepted issue with an owner, compensating controls, review date and sign-off. The public CI gate remains strict. Approve TLS, authenticated access, network egress, log redaction, PDF upload isolation or an explicit upload restriction, credential rotation, and alerts. |
| Backup, restore and incident readiness | The deployment owner, recovery owner and backup-key custodians. | Approve the real host, encrypted off-host storage, keys and least-privilege access, retention, backup alerts, RPO/RTO and a completed restore on separate infrastructure. Replay account deletions and source takedowns before reconnecting a restored service. Verify old tokens fail, historical derivatives comply, and operators reissue current grants. The local restore quarantine is only part of this sign-off. |
| Hosting budget and deployment | The project owner or authorized payer. | Approve purpose, provider, region, instance class, domain or subdomain, expected and maximum monthly spend, storage/backups/logging and which accounts may deploy. Keep the frontend behind an approved HTTPS origin. No paid account, public deployment, domain or registry was created here. |
| Operator assignment | NextWork's named service owner. | Supply actual local account UUIDs for `NEXTMOVE_SOURCE_OPERATOR_IDS`. Approve who verifies source ownership, records approvals, runs imports and handles takedowns. Keep private correspondence and signatures outside the public repository. |

## Optional. Obtain only if you enable the feature

| Integration | Approver and evidence |
| --- | --- |
| Jooble India aggregation | Request the India regional API key from Jooble. Ask Jooble in writing about commercial participant display, storage, indexing and ranking, permitted fields, refresh quota, retention, original ATS/application URL attribution, sublicensing and deletion. A key confirms API access, while a written licence covers downstream uses. Compare a scoped India sample before paying or enabling the feed. [Jooble India key request](https://in.jooble.org/api/about) · [Jooble REST API](https://help.jooble.org/en/support/solutions/articles/60001448238-rest-api-documentation) |
| Adzuna | Request confirmation of actual India API support first. Obtain organizational trial terms for evaluation and then a separate commercial agreement if coverage and rights are sufficient. Confirm price, quota, display attribution, cache and removal. [Adzuna search documentation](https://developer.adzuna.com/docs/search) · [API terms](https://developer.adzuna.com/docs/terms_of_service) |
| Startup directories, university partner exports, or search providers | Obtain reuse terms from the publisher/provider for the specific directory/export and fields. Get destination-site inspection permission where required. A search-provider permission does not cover downstream ATS content. Enter the reuse reference in the seed manifest. |
| Internshala, Naukri, Unstop, Wellfound, Indeed or LinkedIn | Ask the relevant platform for a documented partner feed and signed commercial usage rights. Keep automated collection disabled unless the agreement explicitly provides an allowed method and scope. |
| Gmail | Obtain Google approval for the actual production OAuth project and restricted scopes, with a Google-required security assessment if applicable to the server-side flow. Approve the verified domain, consent screen, privacy notice, Limited Use handling, per-user grant/revocation, and deletion. Gmail access does not grant the right to copy private alerts into the shared catalogue. [Gmail scope classes](https://developers.google.com/workspace/gmail/api/auth/scopes) · [Restricted scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification) |
| Google Calendar | Obtain the Google project owner's authorization and any OAuth verification Google requires for the chosen Calendar scopes and audience. Test opt-in and revocation independently; only enable the minimum applicable scopes. [Calendar OAuth scopes](https://developers.google.com/workspace/calendar/api/auth) |
| Employer application submission | Separate permission from the employer and ATS platform for the exact form and production integration, plus a separate security/quality decision. Original application links and manual submissions can remain in the baseline. |
| Hosted LLM | Approve the exact provider, pinned model, permitted data classes, processor and retention terms, licensed source disclosure scope, server-side project credential, provider billing controls and explicit USD caps for test runs and suites. Require per-turn consent. The synthetic-only Phase 16 benchmark can then be run against that provider. Participant-data hosted reasoning requires a new release review. [Model setup and restrictions](model-provider-architecture.md) |
| Remote MCP | Obtain separate deployment, security and privacy approval for an authenticated transport, account binding, client allowlist, hosting budget, monitoring and incident response. Local STDIO stays available on trusted hosts. |

## First organizer or employer message

**Subject — Permission to display selected postings in the NextWork AI private pilot**

Hello [Recruiting Operations, Programme Office or Legal team],

I’m [name], operating NextWork AI through [legal entity]. We plan to invite [cohort size] consenting adults in India to discover early-career opportunities through a private workspace. We would like written permission to use [exact official source page, ATS tenant and documented read endpoint, or organizer export].

Please confirm whether we may (1) verify and collect the named source, (2) store and display the title, employer/organizer, location or explicitly stated India eligibility, category, original announcement and application URLs, and source/observation metadata, and (3) use those fields for internal discovery, filtering and ranking. Applications remain on the original site and we will not send you applicant data. Please separately indicate which optional fields we may store and display, such as eligibility, deadlines, programme stages, salary or descriptions, and whether local indexing of descriptions is allowed.

Please specify any restrictions on commercialization, audience, collection rate, retention, attribution, takedowns, the agreement expiry date and whether an additional ATS agreement is required. We can start with a metadata-only pilot and keep full description reuse disabled.

Thank you,  
[name and legal operator]  
[official contact and project domain]

Keep the reply private. Once received, record the approval reference, allowed fields, scope and dates in Source administration. Do not mark the source active while ownership or terms are unresolved.

## Evidence from the completion run

The isolated ARM64 release stack reached migration `0011`. Its authenticated browser flow stored and displayed a synthetic programme with its original link, then revoked it. A dump into a separate restored database copied the fixture and was quarantined before reconnecting any client. The quarantine reset one grant and removed one restored bearer token. This was a local restore drill, without off-host storage or a production recovery sign-off.

Trivy reported **47 high and zero critical findings in the API/worker image**, and **46 high and zero critical findings in the web image**. None of those high findings had a fixed version in this scan. The ARM64 PostgreSQL clearance candidate, isolated browser and Redis each reported zero high or critical findings. These are measurements on the exact local image IDs. Native target-architecture scanning and a reviewed decision on unresolved advisories remain open. [Measured completion report](../evaluation/phase15-coverage-report.json)
