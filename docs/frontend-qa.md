# Phase 12 frontend review

Verified on 9 December 2026 IST using Chromium on Apple Silicon, Node 24.22.3, pnpm 11.25.0, the production-mode Next.js build, FastAPI and PostgreSQL. The local public site runs at `http://127.0.0.1:3000/`. [Setup](developer-guide.md#open-the-nextwork-workspace)

## Functional verification

| Check | Measured result |
| --- | --- |
| `pnpm typecheck`, `pnpm lint`, `pnpm build` | Passed. |
| `pnpm test` | 4 Vitest tests passed. Covered the proxy allowlist, unsafe external URLs, and incomplete or malformed SSE frames. |
| `pnpm test:e2e` | 5 Playwright tests passed. Covered keyboard interaction with tabs, FAQ, theme persistence, 320px public navigation, auth guard, valid and invalid sign-in, account session display, profile save, résumé upload, discovery filters, bookmarks, manual application review, table and Kanban, command palette, and assistant streaming. |
| axe in Playwright | Zero reported violations on the dark homepage and the signed-in application tracker in the tested states. The scan is automated and does not cover every screen or assistive technology. |
| PostgreSQL-enabled Python suite | 203 passed in 28.53 seconds. Includes API resource ownership, integration boundaries and database tests. |

The browser used a disposable account and a labelled synthetic PDF. The agent test used a deterministic planner in an explicitly enabled test server. The FastAPI endpoint, PostgreSQL persistence, MCP tool and browser SSE transport were real. Hosted inference was outside this run. Application review exercised preview and local controls with no submission to an employer.

## Screenshot audit

The gallery contains 46 routes or detail states at each of three viewport widths, for 138 screenshots. Viewports were 1440 × 900, 768 × 1024 and 390 × 844. The separate browser flow tested 320px. Captures include public pages, onboarding, workspace sections, and detail screens for a stored listing, an application draft and an assistant run. Private examples use a QA profile. The public product walkthrough labels illustrative data.

The audit caught a broken direct link to the résumé step, an account identity request missing from the web proxy allowlist and repeated tool rows in the assistant conversation. The corrected build returned HTTP 200 at all 138 captures with no document-level horizontal overflow or visible request-error panels. [Local gallery](/Users/kushanava/.codex/visualizations/2026/12/09/nextmove-phase12/index.html) · [Capture report](/Users/kushanava/.codex/visualizations/2026/12/09/nextmove-phase12/review-report.json)

## Performance

Lighthouse 13.7.0 ran once per URL using its mobile or desktop preset against port 3000 in production mode. These are local lab measurements. Network deployment, authenticated pages and field performance were outside this sample.

| Route and preset | Performance | Accessibility | Best practices | SEO | FCP | LCP | TBT | CLS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `/` mobile | 100 | 100 | 100 | 100 | 0.8 s | 0.8 s | 30 ms | 0 |
| `/features` desktop | 100 | 100 | 100 | 100 | 0.2 s | 0.2 s | 0 ms | 0 |

[Homepage Lighthouse JSON](/Users/kushanava/.codex/visualizations/2026/12/09/nextmove-phase12/lighthouse-home-mobile.json) · [Features Lighthouse JSON](/Users/kushanava/.codex/visualizations/2026/12/09/nextmove-phase12/lighthouse-features-desktop.json)

## Reproduce the checks

Run `pnpm typecheck`, `pnpm lint`, `pnpm test`, and `pnpm build` from `apps/web`. Install Chromium with `pnpm exec playwright install chromium`. `pnpm test:e2e` runs public tests against port 3000 by default. Set `NEXTMOVE_TEST_TOKEN` and `NEXTMOVE_TEST_PDF` for the private journey. Use a disposable profile and a synthetic PDF because the test updates that profile and creates an application draft.

To include the assistant test, launch its dedicated API from the repository root.

```sh
NEXTMOVE_TEST_AGENT=1 uv run --locked --extra api --env-file .env \
  uvicorn --app-dir apps/web/tests agent_fixture:app --host 127.0.0.1 --port 8001
```

Start a separate frontend in `apps/web` with `NEXTMOVE_API_URL=http://127.0.0.1:8001 NEXTMOVE_SITE_URL=http://127.0.0.1:3001 pnpm start --hostname 127.0.0.1 --port 3001`. Run `NEXTMOVE_TEST_WEB_URL=http://127.0.0.1:3001 NEXTMOVE_TEST_AGENT=1 pnpm test:e2e` with the test token and PDF already in the test shell environment. For screenshots, set `NEXTMOVE_REVIEW_DIR` to an output directory and run `uv run --locked --extra api --extra applications python apps/web/tests/review.py` from the repository root using the same test URL and token.

## Current product boundaries

- Access is private beta with operator-issued tokens. Public signup, billing, browser-based initial OAuth and GitHub grants stay unavailable in this API release. Existing automation controls and supported revocation work from the workspace.
- Discovery covers the stored recruitment catalogue. Hackathon and research feeds, confirmed deadlines and an interview calendar require corresponding data. Advanced filters that lack server support operate only where the current page exposes the needed fields. See the capability table for which filters are available.
- Applications to employers use their original portals. The workspace supports exact-payload review and explicit applicant-reported tracking. Recruiter messages and full application status transitions are absent from the API.
- Assistant attachments and a hosted provider live run were outside this release. Conversation ownership, explicit consent, trace rendering and SSE were exercised with the test planner. Public reports and screenshots use account-safe examples.
- Bookmarks, saved searches, the onboarding location and learning milestone checkmarks are device-local. [API capability matrix](frontend-architecture.md#product-truth-and-capability-boundaries)
