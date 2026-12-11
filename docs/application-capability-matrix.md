# Application capability matrix

| Provider | Level | Discovery and drafting | Inspection, fill and upload | Submission and confirmation |
| --- | --- | --- | --- | --- |
| Greenhouse | draft_assisted | Permitted listings, approved profile evidence and manual drafts | User completes the employer form | Manual submission and applicant-reported status |
| Lever | draft_assisted | Permitted listings and manual drafts | User completes the employer form | Manual submission and applicant-reported status |
| Ashby | draft_assisted | Permitted listings and manual drafts | User completes the employer form | Manual submission and applicant-reported status |
| Other portals | manual_only | Original application link where available | User completes the employer form | Manual |
| Test portal | fixture_only | Synthetic job and form fixtures | Planned and validated field mapping in an isolated Playwright context | Explicitly approved fixture payload and fixture receipt |

The API exposes these declarations. It does not convert possession of a fixture adapter into permission to fill or submit on a real portal. Before adding an authorized connector, require a current employer and platform grant for the exact site, job, action, user data, operating terms and approved browser behavior. Then verify forms, identity, files, exact payload approval, duplicate prevention, unknown outcomes and user interaction through controlled test evidence.

A user-visible companion could let an applicant apply at the original site while reviewing each field. Production host permissions, extension distribution, typed write permissions, document handling and owner identity would need separate design and review. This phase keeps the browser handoff and assisted drafts. Credentials, OTPs, employer sessions and anti-bot restrictions remain under employer and user control.
