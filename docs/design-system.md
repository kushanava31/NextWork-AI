# NextWork design system

NextWork is an evidence-led career workspace for students and early-career professionals in India. The public site uses editorial layouts. The workspace puts results, evidence and actions within reach. The design tokens and responsive rules are implemented in `apps/web/app/globals.css`.

## Visual direction

- **Wordmark.** Use a plain text NextWork mark with compact tracking, medium weight, and a small typographic AI suffix only where the full product name matters. One-colour treatment and generous clearance work on both themes. A semantic heading or real text is preferable to an image for the mark.
- **Composition.** Use fine rules, an ordered grid, flat white or near-black surfaces, and column changes between sections. Tables and editorial rows carry most of the detail. Reserve an outlined container for a genuinely bounded region such as a product preview, dialog, or evidence panel.
- **Proof.** The public product walkthrough labels illustrative data. The screenshot gallery uses an anonymized test profile and stored opportunity records with attributable sources. [QA report](frontend-qa.md)
- **Tone.** Prefer “Check eligibility” and “Review source” to claims about outcomes. Distinguish issuer, source, observation time, applicant report and employer confirmation. Private-beta copy explains who can access the product. Use qualitative progress tied to an action or evidence count.

## Typography

Use this stack on the root, native form controls, tooltips, portal content, SVG chart text, and documentation screens. Use inherited font settings even for code-like tool identifiers. No proprietary fonts are downloaded or bundled.

```css
font-family: -apple-system, BlinkMacSystemFont,
             "Helvetica Neue", Helvetica,
             Arial, sans-serif;
```

| Role | Size and leading | Weight / tracking |
| --- | --- | --- |
| Editorial hero | `clamp(2.375rem, 6vw, 4.75rem)` / 1.03 | 600 / −0.05em |
| Public page title | `clamp(2rem, 4vw, 3rem)` / 1.1 | 600 / −0.04em |
| Editorial section | 28–36 px / 1.15 | 600 / −0.025em |
| Workspace heading | 24–32 px / 1.2 | 600 / −0.025em |
| Component heading | 16–20 px / 1.35 | 600 / −0.01em |
| Body and controls | 14–17 px / 1.5 | 400–500 / normal |
| Supporting labels | 12–14 px / 1.45 | 400–500 / normal |

Keep reading widths near 60–66 characters, shortening the hero lede further. Apply `font-variant-numeric: tabular-nums` to pay, dates, counts and score columns. Use `Intl.NumberFormat('en-IN')` and format compensation from the source currency and period. Show INR where disclosed. Omit precision the backend does not provide.

## Semantic colour tokens

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `--background` | `#FFFFFF` | `#0A0A0A` | Main canvas |
| `--foreground` | `#111111` | `#F5F5F7` | Primary text |
| `--surface` | `#F5F5F7` | `#141414` | Rails, grouped rows and demo background |
| `--surface-elevated` | `#FFFFFF` | `#1C1C1E` | Dialogs and floating panels |
| `--text-secondary` | `#6E6E73` | `#A1A1AA` | Supporting text |
| `--border` | `#E5E5E7` | `#2C2C2E` | Decorative separators |
| `--control-border` | `#88888F` | `#72727C` | Boundaries needed to identify an input |
| `--primary` | `#171717` | `#F5F5F7` | Main action background |
| `--primary-foreground` | `#FFFFFF` | `#111111` | Main action label |
| `--accent` | `#0071E3` | `#2997FF` | Focus ring and selective interactive state |
| `--link` | `#0061C4` | `#2997FF` | Linked copy, including text on muted surfaces |
| `--success` | `#16803C` | `#4ADE80` | Confirmed success with a text label |
| `--warning` | `#B45309` | `#FBBF24` | Review or caution with a text label |
| `--destructive` | `#DC2626` | `#F87171` | Destructive emphasis |
| `--destructive-text` | `#B91C1C` | `#F87171` | Normal-sized error text on surfaces |

Map shadcn variables to these tokens. Set `--accent` at the design layer for intentional blue use, and override component hover and selected backgrounds to the neutral surface tokens. Light accent on muted surface measures 4.31:1, so body links use `--link` for 5.50:1 on that surface. Light destructive text measures 5.94:1 on muted surfaces. Light and dark secondary text measure at least 4.66:1 and 6.64:1 respectively on the reviewed surfaces. Control borders reach 3.23:1 against the light muted surface and 3.58:1 against dark elevated surfaces. These are calculated token ratios rather than a rendered accessibility audit. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

Support light, dark and system preference. Use CSS media queries as the server-safe default and one early theme preference bootstrap for an explicit user override. Every portal, chart axis, chart tooltip and system control shares the same mode. Marketing previews and screenshots are audited for the same palette. Keep charts neutral except for a small semantic highlight, with names, patterns or labels providing a redundant encoding.

## Layout and breakpoints

- **Spacing.** Base unit 4 px. Use 4, 8, 12, 16, 24, 32, 48, 64, 96, 120 px steps. Editorial groups typically use 64–96 px on desktop and 40–56 px on mobile. Workspace sections use 24–32 px with 8–16 px inside a row.
- **Widths.** Public content about 1200 px wide with 24–40 px gutters. Workspace rail 232 px expanded or 56 px collapsed. Detail/evidence pane 320–360 px above 1200 px when content warrants it. Keep workspace content flexible and let a detail pane become a full page or drawer at narrower widths.
- **Surfaces.** Radius 4 px for labels and controls where suitable, 6–8 px for panels and menus, 10 px for modal windows. Use elevation only to clarify overlap. Desktop dense rows begin at 40–44 px. Mobile tap targets are at least 44 px.
- **Breakpoints.** Design from 320 px up. At 390 px use stacked actions or two short actions only if they fit. Around 768 px switch the sidebar to a drawer and keep table values discoverable in stacked labelled rows. At 1024 px allow a desktop rail. At 1280 and 1440 px use the two-column content and evidence layout where it helps. Keep long headings, salaries and empty states in the responsive audit.

```text
Public home, wide                       Workspace discovery, wide
Wordmark    links      access           Rail | breadcrumbs     search/account
Intent + short lede       product       Rail | title + filters
Get started  Explore      preview       Rail | results with sources | evidence
Feature walkthrough       label         Rail | stable pagination
```

On small screens, the marketing preview comes after the lede and CTAs. Workspace rows become full-width, and selecting one opens its details route. Use breadcrumbs to return, retaining the filter query in the navigation path.

## Interaction and accessibility

| Pattern | Design contract |
| --- | --- |
| Navigation | Clearly labelled menu with an active item, visible focus and a skip link. `Cmd/Ctrl+K` opens a labelled command dialog. Escape dismisses it and returns focus to the opener. Avoid intercepting ordinary typing. Provide touch access to search. |
| Inputs | Persistent labels, helper or error text tied with `aria-describedby`, primary action and cancel. Surface validation next to the field. Use modals for focused confirmation rather than primary page work. |
| Status | Plain-language state labels alongside status icons. Missing information reads “Not provided” or “Not observed”. Applicant-reported submission uses its own label. |
| Async | Keep loading skeletons aligned with real rows. Preserve current rows during refresh. Distinguish an empty account, empty filtered results, revoked session, unavailable feature and network error. Offer retry only when it repeats a safe operation. |
| Motion | 120–180 ms hover, 150–220 ms menu and tab state, 200–280 ms panel and dialog, 300–420 ms below-the-fold showcase reveal. Use opacity and transform, no scroll hijacking or looping. Prefer a static first paint. Under reduced motion show the final state immediately, including tool events and skeletons. |
| Charts and tables | Semantic column headers and sort announcements. Provide an equivalent accessible data table with units, sample scope and dates. Do not put unique evidence in pointer-only tooltips. |
| Confirmation | Review the exact action and data. Use explicit text for irreversible or external outcomes. Progress announcements summarize the outcome, not every stream chunk. |

During the visual review inspect keyboard focus rings, zoom/reflow at 320 CSS px, theme parity and semantic copy. Keep the first page of results usable with keyboard and touch before adding layout toggles or animation.
