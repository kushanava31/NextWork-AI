# NextWork incident response

The service owner is the initial incident commander. Assign a backup operator, privacy decision maker and recovery-key custodians before beta. Record UTC start time, scope, impact, correlation IDs, responsible operator and decisions in a restricted incident record. Share redacted updates with participants through the approved channel.

| Trigger | First response | Evidence needed to restore service |
| --- | --- | --- |
| HTTP outage or bad deploy | Check Caddy and readiness. Compare deployed digests and recent release change. Route to maintenance before rolling back. | Restore approved image set. Keep serving disabled if the previous app cannot read the current migration. Repeat sign-in, API and upload checks. |
| PostgreSQL down or saturated | Suspend background writes. Check disk, backups, connections and database health. Avoid speculative schema changes. | Confirm current revision and count checks, then restore encrypted data in quarantine if needed. Reconcile deletions and refresh credentials before promotion. |
| Redis or worker failure | Inspect broker health and backlog. Suspend Beat if repeated dispatch is amplifying load. Allow in-flight tasks to drain and leases to expire. | Restart Redis/worker then Beat, check idempotent durable state and terminal failures. Investigate unknown remote action outcomes manually. |
| Source errors or rights withdrawal | Disable the implicated board, preserve non-personal run metadata and inspect registry decisions. | Require a verified source response and written authorization. Recheck retention and takedown. API transport errors alone never expire listings. |
| LLM outage or budget alert | Disable hosted reasoning, leave local workflows available. Correlate incomplete usage and provider events. | Verify cost ceilings, provider status and an authorized test account with synthetic input. |
| Browser fixture failure | Stop the fixture worker and check image provenance, resource limits and logs. | Re-run the networkless smoke with disposable browser context. Employer portal submission remains unavailable. |
| Credential exposure or account takeover | Contain affected ingress or integration and revoke active sessions. Rotate affected key material at the issuer and the service. Escalate through the named privacy/security contacts. | Confirm old sessions, credentials and OAuth grants fail. Review owner-scoped audit records, access and exposure window. |
| Confirmed or suspected data leakage | Stop affected routes or processing, limit access and preserve evidence securely. Let the privacy owner decide notices and statutory reporting deadlines with counsel. | Document data, recipients, affected owners, containment and verified closure. Run owner-boundary tests before restoring access. |
| Vulnerability disclosure | Publish the monitored security contact before enrollment. Acknowledge privately, classify impact, produce a tested fix or disable the feature. | Rescan exact target images, verify mitigation and record the review and communication decisions. |

Establish an explicit transfer of incident command and review each incident before reopening a feature. Maintain the incident contact and legal escalation numbers separately from this public repository. [Operational runbook](operational-runbook.md)
