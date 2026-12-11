# NextWork release clearance

[Phase 19 engineering evidence and current release decision](phase19-production-engineering.md) · [Current approval checklist](release-gates.md)

Prepared 9 December 2026 IST. Use this record to decide which features may be offered to the first group of consenting adult students. Written clearance applies only to the feature, board, environment and terms it names.

## Proposed first participant beta

Use only employer-authorized listings, original application links and manual application tracking. Keep Gmail, Calendar, hosted inference, employer submission automation and remote MCP outside this release. The local MCP server can continue to run over STDIO. Clearing optional integrations can proceed separately. Without an authorized board, use synthetic data for demonstration and usability testing.

| Gate | Who can close it | Required evidence |
| --- | --- | --- |
| Container security | Release/security owner | Exact production image digests, scans for the target architecture, and regression evidence. Fix known high and critical findings with available patches. Escalate unresolved findings for a written, time-limited disposition based on vendor status and exposure. Keep the CI gate active until that disposition is approved. |
| Listing rights | Employer board owner and ATS representative where the contract requires consent | Written decision for each board identifying allowed fields, collection rate, private display, retention, ranking and caching, original link attribution, and removal contact. Record expiry and expansion restrictions. |
| Google OAuth, only if enabled | Google project owner and Google's verification team | Approved scope set for the named project, documented security assessment outcome where required, and tested grant, limited processing, revocation and deletion. A test-user grant is evidence of a working test, with a separate status from approval. |
| Privacy and recovery | Named service operator, privacy reviewer and recovery owner | Signed data inventory, notice and retention schedule. Verified deletion including backup replay, authenticated encryption, an off-host recovery exercise, response contacts and evidence of disk, alerting and key recovery. |
| Employer submission and remote MCP | Out of scope for the first beta | Employer submission stays on the original ATS portal. Remote MCP requires a separate launch decision and review if the scope changes. |

## Container remediation and acceptance

### Verified candidate results

Trivy 0.69.3 reported zero high and zero critical package findings in the rebuilt PostgreSQL and browser images on ARM64 and AMD64. Both original CVEs were absent. Chromium completed the fixture smoke test with networking disabled on ARM64 and under AMD64 emulation. The PostgreSQL candidate booted on its own Alpine volume, reached schema `0009`, loaded pgvector `1.0.0` and passed a vector distance check. The original 3100 stack and its data were left in place. CI now tests the candidate Compose project.

| Scanned image | Platform | Image config ID |
| --- | --- | --- |
| PostgreSQL candidate | ARM64 | `sha256:c20c90aa19395a69c921ffa092c5ee35c6cd47db320cea022d27d43e5310cb91` |
| PostgreSQL candidate | AMD64 | `sha256:23be8c3a3b150ed5ace2f489e6382085d9a739031fbf329ac5c5d364c832c7ea` |
| Browser candidate | ARM64 | `sha256:c255746eaee747e43e3f8a22634412b68648d81468eee41f3f13b859f62bc86d` |
| Browser candidate | AMD64 | `sha256:71db04beddb315aedfc7772eb872c1e19fb97ed829efb747c007103949f47259` |

The API and web runtimes still carry the Phase 14 high-severity findings. Run the full release image gate on a native AMD64 runner and fix or formally disposition those findings against the exact digest before inviting participants. The local zero counts for PostgreSQL and Chromium do not certify the full stack. [Phase 14 scan baseline](deployment-readiness.md#security-evidence)

The [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-6653) lists the vulnerable Debian 13 libxml2 package and no stable backport. Ubuntu 24.04 lists this advisory fixed as of package version `2.9.14+dfsg-1.3ubuntu3.8`. The browser candidate uses Ubuntu 24.04, refreshes system packages and still runs without networking or persisted credentials. It is used for fixture checks only. [Ubuntu advisory](https://ubuntu.com/security/CVE-2026-6653)

The PostgreSQL candidate uses PostgreSQL 16 on Alpine 3.24 with the same pgvector 1.0.0 extension. It uses Alpine libxml2 and retains the upstream entrypoint with gosu 1.19 rebuilt on a patched Go toolchain. Scan the actual image for both reported CVEs and all other high or critical findings. [pgvector release](https://github.com/pgvector/pgvector/releases/tag/v1.0.0) · [Go advisory](https://pkg.go.dev/vuln/GO-2026-4337)

Use a new Compose project and a new Alpine volume. Take a logical dump of the isolated staging database and verify restore, extension availability, profile/export reads, string search, and deterministic order for representative Indian-language names. Debian and Alpine can sort text differently. A verified rehearsal is required before any cutover. A production restore needs its own rollback and deletion reconciliation plan.

```sh
# Prepare a new private secret directory and use a free loopback port.
export NEXTMOVE_SECRETS_DIR=/absolute/path/to/new-clearance-secrets
export NEXTMOVE_SITE_URL=http://127.0.0.1:3110 NEXTMOVE_WEB_PORT=3110
export NEXTMOVE_DEPLOY_PROJECT=nextmove-clearance NEXTMOVE_COMPOSE_OVERRIDE=deploy/compose.clearance.yaml
deploy/init-secrets.sh "$NEXTMOVE_SECRETS_DIR"
docker compose -p nextmove-clearance -f deploy/compose.yaml -f deploy/compose.clearance.yaml up --build --wait
deploy/ops.sh status
```

Never mount the Debian database volume into the Alpine image as an upgrade step. Preserve the existing deployment while validating candidate images.

## Request listing rights in writing

Start with one board for the first pilot. The bundled board identifiers are `dnb` (Dun & Bradstreet / Lever), `razorpay` (Razorpay / Greenhouse) and `sarvam` (Sarvam / Ashby). Lever explicitly permits third-party collection of published postings in its API docs. Verify the downstream use with the employer and applicable terms. Greenhouse and Ashby's public API access also leaves downstream rights to be confirmed. [Lever Postings API](https://github.com/lever/postings-api) · [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html) · [Ashby Public Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api)

Keep this record for each board.

| Record | Value |
| --- | --- |
| Employer, ATS, exact board URL and allowlisted fields | Pending |
| Approver, authority and written reference | Pending |
| Beta audience, permitted display and ranking uses | Pending |
| Collection frequency and cache, expiry, and removal agreement | Pending |
| Conditions, effective date and review date | Pending |

### Employer and ATS request draft

**Subject — NextWork pilot permission to display and link selected early-career roles**

Hello [Recruiting Operations / Legal team],

I’m [name] from [legal operator] and I’m preparing an invitation-only NextWork pilot for adult engineering students in India. I’m requesting written permission to use postings from [exact board URL] for that pilot.

Our proposed scope is to collect the published title, employer, location, job type, publication date and original application URL from the documented public API. We would display them only to invited participants and link each listing back to your own portal. Students apply directly there. Could you confirm whether we may store those fields temporarily, rank results within the pilot, and link to the original postings? If you permit descriptive text for evidence or local search, please specify what text we may display or index, and on what retention terms.

Please let us know the permitted refresh frequency, attribution and takedown contact, and whether we need separate ATS permission. We can exclude descriptions, recruiter details and any fields outside the approved scope. No application submission or applicant-data transfer is proposed.

Thank you,  
[name] · [legal operator] · [contact email and product domain]

If a board allows links only, implement and test a link-only ingestion path or leave the board disabled. The current full-description importer is only appropriate when its stored fields and downstream use are expressly covered.

## Google OAuth submission packet

Use a dedicated Google Cloud project for production. The project owner needs a verified domain, product home and privacy pages, accurate branding, a support contact, exact OAuth client type and redirect configuration, a scope justification, a demo video, and test access for the reviewer. Restrict non-production projects to designated test users. External Testing may limit testers and shorten refresh-token lifetimes. The current Desktop client uses a loopback operator flow. Before inviting participants to connect in a hosted browser, implement and test a proper per-user server OAuth flow with state, PKCE where applicable, identity binding, revocation and Limited Use controls. [Google app states](https://developers.google.com/identity/protocols/oauth2/production-readiness/overview) · [Submit for verification](https://support.google.com/cloud/answer/13461325)

Draft scope justification for the proposed design:

- **`gmail.readonly`** — the user authorizes access for recruitment-message tracking. Processing is limited to a dedicated, user-selected label. Document the actual requested message fields, which fields are retained, where they are processed, retention, and the deletion path. Google marks the scope Restricted even when the application narrows its own requests by label. Ask Google to confirm this use case under its Gmail policy and follow its security assessment instructions before enabling the server-side integration. [Gmail scope classification](https://developers.google.com/workspace/gmail/api/auth/scopes) · [Restricted-scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification)
- **`calendar.app.created`** — separately opt in to create a NextWork calendar and manage follow-up reminders there. Verify the current classification and required steps in the Cloud project and choose the narrowest workable scope. Keep Calendar disabled if its verification and end-to-end tests are pending. [Calendar scopes](https://developers.google.com/workspace/calendar/api/auth)

A test account can verify screens and revocation. Google issues OAuth approval. A security assessment or any service with charges needs separate spending authorization.

## Privacy and recovery sign-off

The local drill encrypted a synthetic Debian PostgreSQL dump with age and restored it to a separate Alpine database. A second pre-deletion encrypted backup restored the synthetic account, after which I replayed deletion through the account API and verified the older token returned HTTP 401 for export. Off-host storage, key custody, retention and alerting are still awaiting the operator's environment and sign-off.

The Indian commencement notification phases in the Digital Personal Data Protection Act. It schedules Sections 11–17 and several core provisions for 18 months after the November 2025 publication. Review the laws and obligations applicable on the actual launch date with the named privacy reviewer. The following sign-off is for the operator's launch decision. [Official commencement notification](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf) · [DPDP Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf)

- Name the legal operator, support/grievance contact, security incident owner, backup key custodians and approved data processors. Approve the participant notice.
- Record data categories, purposes, sharing, deletion and retention for account settings, extracted résumé text, application notes, voluntary feedback, logs, backups and allowed integrations. Verify the actual product wording matches. Restrict the initial cohort to adults using the documented invitation process.
- Exercise correction, export and deletion with a test account. Keep the PDF parser unavailable to participants until its isolation and limits are verified, or separately approve and document its risk.
- Select encrypted off-host storage and approve retention and recovery targets. Test key recovery, backup verification, restore to a separate host, application login/export on the recovered dataset, backup age alerting and access restrictions.
- Delete a test account after backup. Restore the older copy offline, replay deletion before the restored copy can serve traffic, and verify the account, export and old token cannot be recovered from the live service. Record timing and operator sign-off.

Closure record: owner [pending], reviewer [pending], exact deployment and commit [pending], evidence links [pending], decision and date [pending].

### Phase 15 implementation update

The strict Compose catalogue now excludes legacy unmanaged boards and accepts only explicit, current source approvals. The source registry supports a metadata-only path and records the decision reference, attribution, refresh, and retention. These controls enforce an operator's recorded decision. They do not grant new employer or provider rights. [Source permission policy](source-permission-policy.md)
