# NextWork authentication architecture

NextWork uses invite-gated email links as the browser default. The operator can disable new registration while existing verified accounts continue to sign in. The standard library generates random opaque credentials and hashes them for storage. Existing PostgreSQL session expiration, revocation and encrypted HTTP-only web cookies handle authenticated access. An existing local operator can still use the collapsed token entry.

## Authentication selection

| Option | Decision |
| --- | --- |
| Passwordless email | Included. Fits an invite-only pilot and makes email verification part of registration. Requires a trusted TLS SMTP relay and sender reputation management. |
| Google sign-in / OIDC | Consider separately when an issuer and approved production client exist. Subject and issuer would identify an account after token validation. Gmail and Calendar grants are scoped integrations and do not sign users into NextWork. |
| Passwords | Deferred. Password reset, credential stuffing protection and storage would add work without improving this pilot. |

The operator authorizes an email with `python -m nextmove_ai.api.email_auth EMAIL`. New accounts require the recipient to request registration, accept the versioned beta data terms and consume a 15-minute email link before its invite expires. Existing accounts use the same inbox for login. Recovery revokes prior sessions. A verification request locks and consumes one challenge. It creates the verified identity, profile, preferences and session in the same transaction. Invitations and unverified addresses do not create profile records.

Unknown and uninvited addresses get the same acknowledgement as eligible addresses. Each address has a request limit on top of existing API limits. The link carries its random secret in a URL fragment. The browser clears it from its location and only exchanges it following an explicit click, so ordinary link scanning does not consume it. The browser-side server route sets the cookie and never returns a raw application bearer token to JavaScript. Logout supports revocation of the current session and all sessions. Delete account revokes owned data under the existing guarded deletion route and removes verification data for the established email.

Configure a TLS relay using `NEXTMOVE_SITE_URL`, `NEXTMOVE_SMTP_HOST`, `NEXTMOVE_SMTP_PORT`, `NEXTMOVE_SMTP_SENDER` and, if needed, username and password. Inject credentials from a private deployment overlay. `NEXTMOVE_SMTP_PASSWORD_FILE` may point to a mounted secret read by the container boot script. The public origin requires HTTPS outside loopback development. No actual relay was configured during the phase. Production retention and abuse monitoring need operator ownership. [OWASP one-use recovery links](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)
