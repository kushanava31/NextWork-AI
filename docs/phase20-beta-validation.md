# Phase 20 private beta validation

The local build prepares a controlled adult beta. The user study is pending. Phase 15 established source permissions and coverage records. Phase 16 validated a hosted model under controlled conditions. Phase 17 measured profile/ranking/trust with labelled fixtures. Phase 18 expanded user workflows. Phase 19 measured local production-shaped services and isolated the PDF worker. None of those measurements proves value for a participant cohort. [Source audit](phase15-audit.md) · [Agent validation](phase16-agent-validation.md) · [Career intelligence](phase17-career-intelligence.md) · [Product functionality](phase18-product-functionality.md) · [Infrastructure evidence](phase19-production-engineering.md)

## Operator setup and study handoff

1. Keep `NEXTMOVE_BETA_ENROLLMENT_OPEN=false` until source use, privacy, incident response, recovery and hosting are approved. Apply migration `0016` in a separate stage and verify readiness. Configure only approved features. Create operator access via the existing trusted process and put operator account UUIDs in `NEXTMOVE_BETA_OPERATOR_IDS`. The source administration allowlist is independent. Keep the UUID list and bearer tokens scoped to private operator workflows.
2. Test SMTP delivery with approved credentials and a disposable inbox before inviting users. Once explicitly approved, set `NEXTMOVE_BETA_ENROLLMENT_OPEN=true` and `NEXTMOVE_EMAIL_REGISTRATION_ENABLED=true`. In `/app/beta-admin`, select a cohort slug, confirm adult eligibility and create an expiring invitation. This records eligibility without sending mail. Manually share approved instructions. The participant requests a one-use, short-lived email link.
3. The participant can add a role and discover during onboarding with no résumé, GitHub or Gmail. Explain that listings are source-limited, matching can be uncertain, and applications are submitted manually on original sites. Use Settings → Privacy for optionally sharing activity, offering feedback, exporting data and leaving. Integration switches remain governed by the existing gates.
4. Track cohort and participant status by random invitation ID. Review aggregate usage, source coverage, reports, agent status and tokens. Restrict the report queue to operators. Treat supplied comments as sensitive and share only redacted or aggregate results. Run `python -m nextmove_ai.api.beta_research prune` daily via the approved operator scheduler with the configured API database. Backups use the separate retention and purge plan.
5. Run the moderated study and prepare its go/no-go report. Recruit 10–20 consenting adults and expand to 50 only after reviewing results and approvals. Underrepresented target roles or unreliable data should lead to a narrower scope or more coverage work.

## Current data and constraints

There are zero real study participants observed in this phase. No participant survey, interview, paid competitor workflow or public enrollment was attempted. Browser activity data is opt-in and not proof of participant behavior. Local smoke accounts and synthetic listings are isolated fixtures. Authorized live source coverage, delivery with a real email provider, hosted billing and native AMD64 release verification remain pre-enrollment work.

[Competitor public evidence](competitive-analysis.md) · [User research protocol](beta-user-research.md) · [Product metrics and targets](product-metrics.md) · [Pricing scenarios](pricing-research.md) · [Prioritized backlog](product-improvement-backlog.md) · [Public launch decision](public-launch-decision.md)

## Local verification

- PostgreSQL migration `0016` applied in a disposable database. The backend suite ran against disposable PostgreSQL, Redis and Chromium fixtures with **252 passed**.
- TypeScript, ESLint, Ruff, generated OpenAPI types and **4 Vitest tests** passed. The Linux ARM64 production web image built successfully.
- **6 Playwright tests passed** against the local production web container. The two new cases cover creating and expiring an invitation, consent withdrawal, private issue submission and denial of operator access. Initial browser runs surfaced timing and selector issues in the new test. The final run passed after fixing those assertions.
- The desktop-bundled Node failed to load native macOS addons. Local verification used a checksum-verified standalone Node 24.22.3 and the pinned pnpm 12.28.0. No hosted test accounts or paid services were used.
