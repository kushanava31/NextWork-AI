# Integration permissions

## Google Workspace

Browser connection stays off until the operator sets `NEXTMOVE_GOOGLE_WEB_APPROVED=true` and provisions separate Google Web OAuth clients for Gmail and Calendar. Register the exact HTTPS callback `/api/integrations/google/callback` on the approved site origin. Configure the provider's consent screen, verified domains, allowed test users, permissions, encrypted credential key and redirect policy. Use mounted client-secret files or your private secret manager. [Google web OAuth](https://developers.google.com/identity/protocols/oauth2/web-server)

Authorization uses a profile-bound, single-use state and PKCE S256. The web callback exchanges a code only with the authenticated workspace account and redirects to an internal page. The existing Google client validates granted scopes and records the OAuth subject. Refresh tokens remain in the existing encrypted vault. Disconnect clears local credentials and tries provider revocation. Gmail signal deletion is available after disconnect. The existing local desktop consent flow is a fallback for authorized operators. OAuth verification and actual production provider revocation still require direct verification with the chosen credentials.

Gmail requests `gmail.readonly` plus OpenID subject identity. A dedicated recruiting label limits NextWork processing and does not constrain Google's underlying grant. Do not enable participant Gmail until Google has approved the configured restricted-scope flow and any required security assessment, and privacy handling is approved. Only labelled messages receive bounded header parsing. Full body content and attachments are outside this flow. Employer and role agreement, sender hostname, thread fingerprint and time are contextual signals. Application linking is a separate user review. [Gmail scope classes](https://developers.google.com/workspace/gmail/api/auth/scopes)

Calendar uses an app-created calendar and a separate OAuth grant. Private in-app calendar entries do not create Google events or invite attendees. Existing approved automated reminders use the app-created calendar and have no attendee notifications. Calendar authorization and its verification scope are separate from Gmail. [Calendar scopes](https://developers.google.com/workspace/calendar/api/auth)

## GitHub

The one-repository import endpoint is operator-gated and accepts an expiring, fine-grained, read-only token selected by the user for that repository. The credential is used in the server request and is never retained. Refresh means explicitly reauthorizing the same repository and scoring its new snapshot. Revoke via GitHub. The project evidence remains reviewable in NextWork. A GitHub App for durable connection and repository selection has not been implemented. [GitHub App and OAuth access considerations](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps)
