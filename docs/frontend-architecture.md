# NextWork frontend architecture

Phase 12 adds the Next.js application under `apps/web`. The Python modular monolith owns discovery, profiles, scoring, application state and tool execution. FastAPI is the web boundary for that logic and PostgreSQL remains the system of record. [API contract](api.md) · [Backend architecture](architecture.md)

## Design research

| Reference | What carries into NextWork |
| --- | --- |
| [21st.dev component library](https://21st.dev/community/components) | Start with inspectable source and an identifiable author. Use the underline tabs for the public walkthrough and a compact collapsible tool row for the agent trace. See the [source review](component-registry.md). |
| [Apple](https://www.apple.com/) | Lead with one concise promise, one primary action, and actual product imagery. Use native typography and controlled spacing. |
| [Linear](https://linear.app/) | Give the active work item the strongest hierarchy. Use an enduring navigation rail, dense rows, scoped views, and an on-demand detail panel. The public product preview informed the shell. |
| [Vercel Design](https://vercel.com/design) | Use a clear grid, precise alignment, and quiet borders to separate information. Keep the accent selective. |
| [Stripe India](https://stripe.com/in) | Structure long pages around distinct reader questions. Place proof and product detail next to claims. |
| [Notion’s sidebar guide](https://www.notion.com/help/navigate-with-the-sidebar) | Label groups in the user’s language and let the primary content take more width when the sidebar is collapsed. |
| [Raycast](https://www.raycast.com/) | Make the command palette a quick alternative to navigation. Show shortcuts alongside visible actions and keep results and keyboard focus legible. |

The public demos show the relationship between an opportunity, its source and the next decision. The workspace uses the same hierarchy in discovery details, project evidence and application reviews. [Design system](design-system.md) · [Sitemap](sitemap.md)

## Implementation structure

```text
apps/web/
  app/
    (marketing)/[section]/       # homepage layout and statically generated public pages
    (auth)/login/
    (onboarding)/onboarding/     # named steps behind the session guard
    (workspace)/app/            # shared shell and validated workspace subroutes
    api/                         # same-origin browser adapter and SSE proxy
    layout.tsx
    globals.css
  components/
    ui/ registry/ marketing/ workspace/
  lib/
    api.ts api-routes.ts api.generated.ts session.ts sse.ts onboarding.ts
  tests/
```

Next.js App Router server components handle public layout, copy, metadata, and protected layout entry checks. Client islands handle filters, forms, charts, disclosures, the palette, and streams. Use conventional `loading.tsx`, `error.tsx`, and `not-found.tsx` boundaries with feature-specific empty and unavailable views. Route names and nested layouts are defined in the [sitemap](sitemap.md). [Next.js App Router](https://nextjs.org/docs/app/getting-started/installation)

| Stack choice | Use |
| --- | --- |
| Next.js 16.5.1, React and React DOM 19.3.1, TypeScript 5.9.3 in strict mode | Layouts, rendering, route handlers, and compile-time validation. TypeScript 5 stays within the verified OpenAPI generator peer range. |
| Tailwind CSS and its PostCSS adapter 4.3.5, Radix, and selected shadcn patterns | CSS variables, spacing utilities and accessible source primitives checked into the project with the system font stack. |
| Motion 15.0.2 and Lucide React 1.89.0 | A small set of purposeful transitions and one consistent icon set. |
| TanStack Query 5.108.7 and React Table 8.21.3 | Owner-scoped server state and complex tables. The v8 table APIs are the planned baseline. Regular lists stay semantic HTML. |
| React Hook Form 7.93.0, resolvers 7.0.12, Zod 4.6.7 | Accessible authored form state and input parsing. FastAPI remains authoritative. |
| Recharts 3.11.3 with `react-is` 19.3.1 | Lazy-loaded evidence charts in the market workspace with equivalent tables. |
| openapi-typescript 7.13.0, Vitest 5.1.2, Playwright 1.65.2 and axe 4.14.1 | Generated API types and contract, component, browser and accessibility checks. |
| ESLint 10.16.0, TypeScript ESLint 8.75.0 and the Next plugin 16.5.1 | Flat lint config with explicit TypeScript and Next rules. Strict peer resolution rejected the full `eslint-config-next` preset on ESLint 10. The direct Next plugin and TypeScript ESLint resolved successfully. |

The frontend was built and tested on Apple Silicon with standalone Node 24.22.3 and pnpm 11.25.0. Manually adapted registry source is checked into the repository. The app requires no registry CLI at build or runtime. [Component registry](component-registry.md) · [QA report](frontend-qa.md)

## HTTP, identity and state

1. A beta participant enters their operator-issued access token on `/login`. A same-origin server form validates it with `GET /v1/auth/me` and creates an authenticated-encrypted, HttpOnly session cookie. Use an expiry capped by the upstream expiry and a server-managed encryption key. Use `Secure` in HTTPS deployments and `SameSite=Lax`. Reject cross-origin writes. Login failures retain neither the token in browser storage nor the submitted value in rendered HTML.
2. Protected route groups verify the session server-side and redirect to sign-in on missing or expired access. Accept only internal return paths. Companion route handlers forward an allowlist of known Phase 11 calls to a fixed server-side API origin. The browser sends its cookie while the server adds the bearer header upstream. Never forward user-selected hosts or client-supplied identity headers. Logout clears the local session, attempts upstream revocation, and discards private query caches.
3. `pnpm generate:api` reads `/openapi.json` and writes `lib/api.generated.ts`. `lib/api.ts` centralizes browser fetch, typed response parsing and request IDs. The BFF passes through the upstream `Retry-After` header and bounds incoming multipart bodies before forwarding. Private requests use `no-store`. `lib/sse.ts` parses agent events against the documented wire contract.
4. TanStack Query handles owner-keyed queries and targeted mutations. Invalidate documents and profile after upload or review, ranking and growth after preference changes, and application list/detail after a draft or manual outcome. Discovery filters live in URL search parameters. Cancel obsolete requests when filters or route change. Avoid aggressive default retries after validation, permission, or rate-limit responses.
5. Account-scoped local persistence is limited to recoverable UI preferences, saved opportunity IDs, named searches, an onboarding step marker and learning milestone checkmarks. The interface labels those features as saved on this device. Clear private in-memory state on logout or account change. Keep résumé bytes, profile fields, agent messages and API tokens out of local storage. Future sync across devices requires explicit backend persistence and ownership support.
6. Start a turn with `POST /v1/agent/runs` only after affirmative hosted-model consent. Read the authorized proxy stream with browser `fetch`, decode UTF-8 incrementally, and buffer incomplete SSE frames. Resume with `Last-Event-ID` and dedupe by run and event ID. Unmount cancels the stream reader. The backend turn can continue independently. Fetch the run detail after a disrupted stream and stop reconnecting at `run_finished` or loss of authorization. A retry starts a new user-approved turn. The stream renders actual tool events and the final result. [SSE wire contract](api.md#event-stream)

When a student searches for an internship, `discovery.tsx` writes the search, stage and city to the URL. `useAPI` uses that request path and the current account as the query key, so navigation can reuse or cancel the appropriate request. The browser calls the same-origin BFF. The BFF finds the encrypted session, adds the bearer server-side, and forwards the request to FastAPI. The existing catalogue service applies the requested filters in PostgreSQL and returns a page and its continuation offset. The browser renders stored source links and last-seen timestamps from that response.

During an agent turn, the result starts with a run ID. The stream carries frames with IDs and event names. The decoder can receive half a frame in one network chunk and the rest later. The parser buffers the text until the complete frame arrives. `tool_started` and `tool_finished` update the same trace row by step. `run_finished` provides the outcome and stops the reader. On a disconnect, the last observed ID lets FastAPI replay subsequent events from PostgreSQL. [SSE contract](api.md#event-stream)

## Product truth and capability boundaries

| Desired experience | Phase 11 contract and frontend treatment |
| --- | --- |
| Public discovery and account creation | The catalogue is protected. The public opportunity page explains coverage and sends users to the authenticated explorer. Sign-up is private-beta access guidance. A contact or access request form requires a real destination or backend handler. |
| Exact filters and catalogue counts | Query, location, stage and listing state are server filters. Work mode, employment type, original posting host and freshness can filter the loaded page. Sorting is also page-scoped. Pay and experience appear on detail when available. Global sorting and stipend, experience, skill, graduation-year, deadline and computed trust filters need new normalized query support. |
| Matching and trust | Recommendations provide relevance, constraint evidence and match reasons for ranked listings. Display matching and gap evidence on listing detail only where an actual rank exists. Trust reports show the observed finding and its source. Relevance is labelled as a fit score and warnings are signals for review. |
| Hackathons, research opportunities and historical trends | No verified opportunity feeds for either category appear in this API. Keep the named route destinations informational until a feed is supported. Research evidence in a profile remains supported. Role sample and observation windows are real. Emerging trends and location distribution need comparable historical and geographic aggregates. |
| Application pipeline and interviews | The API exposes `manual`, `reported`, `paused`, `preview`, `approved`, `submitting`, `submitted`, and `unknown`. Table and Kanban read the same records. Filters by company or role, state, updated date and application host operate on the current page. Real listings use manual submission. The UI binds approval to the currently displayed digest. Linked Gmail notifications can show possible interview, rejection or offer signals. A transition ledger, manual status moves, full recruiter messages and confirmed interview dates are absent from the contract. |
| Attachments, conversations and agent context | Turns accept `goal`, optionally an owned `previous_run_id`, and explicit hosted-provider approval. Compose a user-visible goal when invoking a contextual action. Do not silently attach profile data or imply file support in chat. Direct users to the existing document upload flow. |
| Google and GitHub | Integration status, eligible workflow controls and Google revocation are available. Initial Google consent and Calendar setup stay in the operator CLI. GitHub analysis currently runs through the existing repository-scoped service with an authorized token. Existing evidence is viewable in the workspace. |
| Pricing, legal and account control | Present the approved private-beta status. Public policies must describe implemented data flows. Billing, public registration, email changes, support delivery and account deletion need real backend or operator processes before interactive treatment. |

## Implementation and review gates

| Subphase | Exit check before starting the next subphase |
| --- | --- |
| 12A research and design | Review these four documents, component source and licenses, the first-release data boundaries, and the proposed experience at narrow and wide widths. |
| 12B public website | Verify every destination and public claim, keyboard navigation, responsive layouts and search metadata. Reserve place in the hero for a labelled demo or the later real screenshot. |
| 12C authentication and onboarding | Exercise issued, invalid, expired and revoked tokens, secure session handling, cross-account isolation, documented skip and resume paths, and PDF validation. |
| 12D application shell | Check navigation, theme, palette and focus restoration on desktop, collapsed sidebar and mobile, including deep links. |
| 12E discovery | Verify real search, filters, pagination, attribution, details and accurate device-local saves against the backend. |
| 12F career intelligence | Verify ownership, profile saves, evidence review, market counts and empty/small samples. Compare each chart with its table. |
| 12G applications | Verify exact preview digest, current approval eligibility, manual submission and unknown-outcome handling. Check the table and Kanban views against identical records. |
| 12H agent | Exercise real SSE framing, reconnect, hosted-model consent, missing configuration, run completion and cancellation of the stream reader. |
| 12I integration and settings | Verify switches and revocation, per-account preferences, offline states and permission descriptions. |
| 12J QA | Run typecheck, lint, unit/component and Playwright tests, axe and production build. Capture and visually inspect public and workspace routes at desktop, tablet and mobile widths. Run Lighthouse on production mode and report the measured result. |

For release measurement, target Lighthouse 90+ where practical on the public homepage and one editorial page. Record date, device profile, test URL, run count, median scores, and key Web Vitals. Use a test-profile workspace for desktop/mobile/tablet captures, never a private résumé or real contact details. A successful build is one check. Release also requires functional, visual, keyboard and accessibility review.

## Phase 12A verification

- Generated OpenAPI directly from the FastAPI application and checked the request shapes used by the sitemap and capability matrix.
- Installed the proposed dependency set in a disposable directory with strict peer dependency checks and install scripts disabled. The full Next ESLint preset failed on ESLint 10 peer ranges. The direct Next plugin and TypeScript ESLint configuration passed strict dependency resolution and linted the temporary probe.
- Generated TypeScript definitions from the actual OpenAPI document. A strict no-emit probe passed with those definitions and representative imports for Next, Motion, Lucide, TanStack, React Hook Form, Zod, and Recharts.
- Checked the local design-document cross-links and calculated the palette contrast pairs. Reviewed published registry entries without installing components into the repository.
- Subsequent gates produced renders, responsive captures and Lighthouse measurements. [Frontend QA and performance](frontend-qa.md)
