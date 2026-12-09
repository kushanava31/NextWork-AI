# NextWork sitemap and journeys

The public site, onboarding and signed-in workspace share design tokens and use distinct layouts. Screens with unavailable feeds or data explain what the current API supports. [Frontend architecture](frontend-architecture.md#product-truth-and-capability-boundaries)

## Public website and access

| URL | Page purpose and destination |
| --- | --- |
| `/` | Explain the product, present the labelled showcase, and direct visitors to beta access or the opportunity overview. |
| `/features` | Explain discovery, reviewed skill evidence, quality signals, learning and application tracking. Link to the relevant walkthrough or authenticated destination. |
| `/how-it-works` | Four steps through profile, discovery, evidence and application preparation. |
| `/opportunities` | Public explanation of current sources and India coverage, with a sign-in route to the authenticated catalogue. |
| `/for-students` | India-first framing for early-career searches, disclosed INR compensation, explicit remote eligibility and academic constraints where available. |
| `/pricing` | Honest private-beta access information with no fabricated plans or payment actions. |
| `/about` | Product purpose and methodology, including how opportunities and skill evidence are attributed. |
| `/contact` | Show a configured support channel if one exists. Otherwise guide visitors to Help and the operator who issued their access. |
| `/help` | FAQ, onboarding walkthrough, access recovery, integration instructions and documentation links. |
| `/changelog` | Dated release entries based on actual implemented changes. |
| `/privacy` | Plain-language data flows, sign-in, document ownership, local preferences, and integrations. Link to operational controls. |
| `/terms` | Reviewable service-use copy and limits appropriate to the beta. |
| `/login` | Validate an access token issued by the operator and establish the browser session. |
| `/signup` | Explain private-beta provisioning and provide an existing-access path. |

### Homepage section order

1. **Header** with wordmark, Product, Features, How it works, For students, Pricing, Sign in and Get started.
2. **Hero** with the headline “Find your next role. Know why it fits.” An India-first lede and two actions sit beside a labelled product walkthrough. An anonymized signed-in capture is available in the QA gallery.
3. **Interactive walkthrough** with Discover, Match, Track, Skill gaps and Assistant. Use keyboard-accessible underline tabs with real actions or identifiable illustrative states.
4. **Problem and response** with compact, paired rows for scattered listings, poor fit, misleading postings, repetitive work, eligibility and skill direction.
5. **Feature sections** for discovery, evidenced matching, quality checks, career intelligence, manual application preparation and tracking. Alternate text-led and product-view sections.
6. **How it works** with the four stages from the walkthrough page.
7. **Built for Indian students** with supported locations, fresher and internship classification, eligibility evidence, disclosed INR and remote-in-India scope. Include a feed in this section when its real coverage is verified.
8. **Career intelligence example** showing a potential skill gap connected to project milestones and evidence. Label example data.
9. **Trust and privacy** covering ATS attribution, private data, grant scopes, explicit consent, and the agent’s actual execution model.
10. **Private beta** explaining access and pricing status.
11. **FAQ** for coverage, manual and authorized application handling, privacy, platforms, résumé analysis, local MCP, and availability.
12. **Final action** with one next step appropriate to private beta.
13. **Footer** with Product, Company, Resources and Legal. “Security information” targets the privacy explanation. “Documentation” targets Help documentation. No social destinations are displayed without a configured account.

## Onboarding

All onboarding pages require a valid session. Account provisioning precedes the flow. Confirmed profile changes are persisted through the API. A local per-account step marker preserves navigation after reload. A user can reopen completed steps to edit them.

| URL | Step and completion |
| --- | --- |
| `/onboarding` | Resume the last completed session step or begin at Profile. |
| `/onboarding/profile` | Enter contact and academic information. Save through the profile endpoint. |
| `/onboarding/resume` | Optionally upload a PDF and review or correct extracted facts. Show the actual accepted or pending state. |
| `/onboarding/career-goals` | Save preferred roles and focus areas available in profile preferences. |
| `/onboarding/preferences` | Save location, role mode, employment type and stipend preferences. |
| `/onboarding/projects` | Add an evidence-bearing project or skip. Explain the authorized GitHub operator workflow. |
| `/onboarding/integrations` | Review available Google integration settings and current status. Show operator authorization steps and allow skipping. |
| `/onboarding/review` | Summarize saved information and unresolved or skipped items. Provide edit links and enter the dashboard. |

## Authenticated workspace

`/app` redirects to `/app/dashboard`. The shared shell contains the collapsible rail, global palette, breadcrumbs, notifications shortcut and account settings. Workspace page headers provide the relevant primary action. Mobile uses a menu drawer and full-page details.

| URL | Contents |
| --- | --- |
| `/app/dashboard` | Greeting, briefing when present, recommendations, application summary, signals and recent agent runs. Empty state proposes one actionable next step. |
| `/app/discover` | Search, facets, source metadata, pagination and named searches saved on this device. |
| `/app/discover/internships` | Preset for internships. |
| `/app/discover/jobs` | Job discovery presets with a transparent choice of supported stage and scope. |
| `/app/discover/hackathons`, `/app/discover/research` | Explain current feed availability and route to supported discovery or research evidence in Career. |
| `/app/discover/[opportunity-id]` | Source-led details, pay where present, observed constraints, optional exact recommendation match, trust findings and manual application preparation. |
| `/app/saved` | Device-local bookmarks with current catalogue details when available. |
| `/app/applications` | Table and Kanban views of the same owned records. Read-only status grouping, filters, and accessible mobile summaries. |
| `/app/applications/[application-id]` | Preview, source, document identity, approval eligibility, and recorded outcome or uncertainty. Show linked notifications separately where available. |
| `/app/career` | Redirect to Profile. |
| `/app/career/profile` | Editable profile, academic information, career preferences and documents. |
| `/app/career/skills` | Skills and evidence review with source links and confidence context. |
| `/app/career/projects` | Owned projects and supporting evidence. |
| `/app/career/skill-gaps` | Role selection, present and missing evidence, and project suggestions. |
| `/app/career/market-intelligence` | Real role samples, skill-demand counts, evidence and sample coverage with equivalent data tables. |
| `/app/learning` | Recommended project milestones and explicitly device-local progress controls. |
| `/app/interviews` | Possible invitation signals and source context. Show scheduling limits. |
| `/app/agent` | Recent runs, opt-in prompt form, and user-selected contextual actions. |
| `/app/agent/[conversation-id]` | Observable turn timeline and sourced final result. The route resolves an owned run UUID and its linked prior turn relationship. |
| `/app/notifications` | Paginated signals, reminders and briefings from the user's actual backend feed. |
| `/app/integrations` | Gmail and Calendar status, opt-in toggles and revocation, plus GitHub instructions. |
| `/app/settings` | Redirect to Account. |
| `/app/settings/account` | Current session and sign-out. |
| `/app/settings/preferences` | API-backed career preferences and theme controls. |
| `/app/settings/privacy` | Data handling, consent and supported local-state clearing. |
| `/app/settings/permissions` | What providers can access and how to revoke or reauthorize. |

## Navigation and indexing

Route groups separate marketing, auth, onboarding and workspace layouts without changing the URLs above. Top navigation exposes major public routes; footer links add documentation and legal destinations. Workspace navigation uses Overview, Opportunities, Career and Workspace groups. The command palette mirrors visible routes and supports real catalogue searches in the signed-in experience.

Public marketing pages get unique titles and descriptions, a deployment-configured canonical origin, and Open Graph metadata using a reviewed public image when available. The sitemap contains public indexable marketing URLs. Auth, onboarding, workspace and API routes stay out of it and use appropriate noindex controls. Public versioned content remains separable from private data and token-bound UI. Do not put account IDs, tokens or personal data into metadata, analytics or screenshot fixtures.
