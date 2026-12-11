# Phase 19 production engineering report

Verified on 10 December 2026 IST against disposable Linux ARM64 containers on Apple Silicon. Private beta remains on hold. No paid deployment, public launch, new commit or push occurred. A read-only GitHub check showed failed runs for older README commits. Those runs provide no evidence for this working tree. The existing preview on port 3128 was left in place. The separate stage serves [NextWork staging](http://127.0.0.1:3130/) on loopback.

## Containers and supply chain

The same Python 3.12 application environment now builds and runs on Ubuntu 24.04. The smaller Python runtime omits package installation tools. The build-only web findings led to a pinned pnpm 12.28.0 upgrade, an Alpine patch step before dependency installation and removal of the bundled npm/Yarn copies. The app dependency entries and integrity pins in the existing lockfile were preserved. Next.js builds and runs on digest-pinned Alpine with standalone assets and without runtime package managers. The browser remains a networkless, disposable fixture. PostgreSQL uses the pinned Alpine target and pgvector extension. Redis, API, browser and PDF runtime bases are pinned. Images still resolve current base package updates when rebuilt. Record and promote the scanned artifact hashes for each release.

| Image | Earlier high | Phase 19 ARM64 high | Phase 19 ARM64 critical |
| --- | ---: | ---: | ---: |
| API, worker and Beat | 47 | 0 | 0 |
| Next.js | 46 | 0 | 0 |
| Chromium fixture | 0 | 0 | 0 |
| PostgreSQL clearance | 0 | 0 | 0 |
| Redis | 0 | 0 | 0 |
| PDF isolation | New | 0 | 0 |

The earlier web builder had 61 high package findings, including 7 in Alpine and 54 in bundled package manager libraries. The rebuilt web and Python builders each report 0 high and 0 critical. The OpenAPI client types and production browser suite passed with the new toolchain. Trivy ran without severity suppression and retained complete advisory records. The high/critical gate leaves lower-severity exposure visible for review. The API scan reported 50 medium and 5 low findings in its Ubuntu packages. The final browser scan reported 102 medium and 18 low with no fix version in the scan database. The browser is a networkless fixture with no participant input or credentials. Keep those reports in weekly release/security review and re-scan whenever a vendor fix is issued. The final PostgreSQL scan found none after rebuilding `gosu` 1.20 and its patched dependency with Go 1.27.5. Remove the fixture image from the hosted stack unless an operator plans to run its smoke checks. Python and JavaScript package audits reported zero known vulnerabilities in their scanned sets. Secret scanning found zero matches in versionable files. This scan excludes Git history and ignored runtime secrets. Hosted GitHub Actions, branch rules and native AMD64 promotion are pending; CI includes Python/PostgreSQL/Redis, matching OpenAPI types, Playwright, migrations, a restore drill, dependency scans, secret scans and exact-image SBOM artifacts. [Image identities and counts](../evaluation/phase19-evidence/arm64/summary.tsv) · [Builder scans before](../evaluation/phase19-evidence/build-before/summary.tsv) · [Builder scans after](../evaluation/phase19-evidence/build-after/summary.tsv) · [Trivy database metadata](../evaluation/phase19-evidence/arm64/trivy-db.json)

## Application security and integration tests

| Check | Observed result |
| --- | --- |
| Python suite with real PostgreSQL and Redis | 249 passed in 115.69 seconds |
| Frontend Vitest | 4 passed |
| OpenAPI and client type compatibility | Regenerated types identical to the checked-in file |
| Static checks | Ruff lint and format, TypeScript, ESLint, Actionlint and Git diff checks passed |

The isolated PDF round trip passed. Malformed, wrong-type, encrypted, blank and 41-page inputs returned 422. Oversized input returned 413. Stopping the worker yielded a 503 on a valid upload. Restart allowed the same route to return 201. The parser enforces child resource budgets and has no integration keys or network route. Image-only scans require a text-based copy. CPU-limit behavior for every possible complex PDF has not been benchmarked.

The local Redis broker delivered two messages for the same synthetic reminder slot. PostgreSQL recorded one attempt and completion was observed after 453 ms, including poll interval. This is a single sample. Automated tests cover stale claims, retry failures, provider revocation, duplicate processing and database migrations. The browser fixture ran in a fresh networkless context. The Playwright production workspace run passed nine tests; one hosted reasoner case was skipped. Tests include manual application review, confirmation gates, authenticated local-agent progress, upload, sign-in, export, deletion and persistence. The first run found two test failures, one default quota 429 during normal navigation and one reused token from a deleted fixture account. Subsequent tests used independent accounts and a higher staging-only quota. Default quota tuning under concurrent real users remains open.

The cross-user checks cover resumes and project evidence, application history and drafts, bookmarks, notifications, OAuth state and connection views, and agent conversations, traces and SSE. Opportunity embeddings index catalogue listings, with no public endpoint for reading raw embedding records or other users' evidence. This verification is scoped to the current REST, Next.js and local MCP surfaces. Live OAuth, SMTP and hosted inference are pending external validation.

## Load and resource observations

Three levels used one synthetic profile, one authorized synthetic listing and eight reads per endpoint. The mix included search, detail, profile and deterministic recommendation reads, plus separate sign-in, upload, concurrent draft creation and local agent/SSE samples at each level. Across 114 measured requests the HTTP error rate was 0% in this run. Both drafts at each level converged to one record, and all three SSE streams completed. Initial authentication outside the timed tests is excluded.

| Concurrent reads | Reads/s | Search median / p95 / p99 | Recommendation median / p95 / p99 |
| ---: | ---: | ---: | ---: |
| 1 | 24.25 | 38.49 / 127.61 / 127.61 ms | 42.54 / 72.90 / 72.90 ms |
| 4 | 19.03 | 75.85 / 757.67 / 757.67 ms | 103.15 / 1142.82 / 1142.82 ms |
| 8 | 42.41 | 134.68 / 255.09 / 255.09 ms | 198.50 / 350.05 / 350.05 ms |

Eight samples per endpoint and local CPU contention make tail percentiles unstable. Upload took 767–812 ms for one small text PDF per level. The local agent accepted in 23–29 ms and streamed to completion in 3.68–4.20 s. A separate activity snapshot showed API 10.01% CPU and 111.6 MiB, web 16.53% and 51.02 MiB, PDF worker 62.91% and 23.23 MiB, worker 0.62% and 132.3 MiB. Those are point-in-time readings, with 2 of 50 database connections and broker depth 0 at the operator check. This does not measure peaks or demonstrate a sustained operating limit. Ingestion used the real ETL against one mocked Greenhouse response. There was no sustained external-source, hosted model or concurrent PDF stress test. [Full latency data](../evaluation/phase19-evidence/load.json) · [Queue observation](../evaluation/phase19-evidence/queue.json)

## Recovery and release decision

A 107,562 byte local encrypted pre-deletion snapshot was restored at Alembic 0015 to a separate database. The serving application's database role could not connect to the quarantine. The pre-deletion copy held the synthetic account's original résumé. The API deleted the live account and rejected the previous token. The later encrypted checkpoint erased the restored account and document, retained one erasure marker and left zero reusable tokens, integration credentials or authorized source grants. Restore plus reconciliation took about 3 seconds at one-second precision in this small local exercise. This measures neither production RTO/RPO nor disaster recovery from an off-host copy. [Recovery transcript](../evaluation/phase19-evidence/recovery.txt)

Complete native AMD64 CI, signed source permission decisions, TLS/egress and authorized email staging, off-host recovery and alert delivery, privacy/retention approval, and infrastructure budget approval before enrollment. Optional integrations can stay off. [Release gate owners and required approvals](release-gates.md) · [Operations](operational-runbook.md) · [Cloud cost](cloud-cost-estimate.md)
