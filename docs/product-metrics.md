# Product metrics and pre-study decision thresholds

Freeze the dates, task order, eligibility rules and thresholds before the first participant session. Start with an enrolled cohort of 10–20 adults. If fewer than 10 complete paired tasks, report raw observations and keep the decision at continue private evaluation. Report counts and denominators at every stage. Avoid percentages for fewer than five respondents and publish only aggregated results.

| Hypothesis | Prespecified primary decision threshold | Evidence |
| --- | --- | --- |
| A. Discovery adds value | At least 60% of active participants in the paired study find at least one eligible, relevant listing they had not seen before. | Canonical-link deduplication, paired task and seen-before label. |
| B. Evidence beats generic filters | At least +10 percentage points in mean participant-level Precision@5 versus rank-by-freshness with the same eligibility filters. | Blind paired top five from the same authorized pool. Missing slots count as failures. Separate eligibility and preference errors. |
| C. Trust checks help | Median confidence improves by at least 1 point on a 5-point scale, and at least half of task completers report one evidence-backed decision change. | Before/after trust review and a coded reason. Check comprehension of uncertainty. |
| D. Gap guidance helps | At least 60% of task completers can name one actionable skill or project priority and cite the supporting requirement. | Instructor-reviewed task answer and voluntary usefulness rating. |
| E. Drafts save time | Paired median preparation time improves by at least 25%, with no reduction in reviewed-draft completeness. | Timed matching mock tasks and checklist. Completion and errors separately. |
| F. Combined workspace helps | At least 50% of active participants use two different workflow families and at least 60% of survey respondents say they would continue. | Voluntary task logs and exit survey. |

Additional readiness targets are 70% of enrolled participants completing onboarding in seven days, 70% of active participants reporting one useful opportunity, 70% positioning comprehension without prompting, zero unresolved critical incidents and monthly observed spend within the approved cap. These targets are proposed until the study owner approves and freezes them. A missed target triggers the matching backlog decision. A met target does not authorize public launch.

## Dashboard definitions

- Invitation and registration denominators are managed cohort records retained in the live database. Deleted accounts leave both counts. A reissued invite for the same address keeps one identifier.
- Optional events store only a pseudonymous internal account key, event type, UTC date and first timestamp for that event/day. No names, device fingerprints, prompts, email bodies, diagnostic contents or query strings are copied into activity events.
- Onboarding, first saved target role, search, saved/dismissed, draft, source links, resume, review, career gaps, project saves, agent completion, feedback and visits are browser observations. “Weekly active” means at least one recorded event in seven days. “Return” means events on at least two UTC days in the 90-day window. These measures cover opted-in participants and are best effort. Registration comes from verified cohort identities even when analytics is off.
- Time to first relevant rating is elapsed time from account creation to the earliest retained currently positive opportunity rating. One rating per user/listing is stored and edits replace it. Treat it as a proxy for first value. Instrumented save and draft activity are separate. The controlled study additionally captures task timestamps and completion without relying on event delivery.
- The relevance dashboard reports total, labeled, positive, and explicitly unseen positive counts with reasons. NextWork recalculates evidence and keyword scores at submission. This descriptive comparison is separate from the blinded ranking experiment. No score is a probability of an offer.
- The experience form stores the latest voluntary response, including minutes saved, interview outcomes, preparation, usefulness and willingness to pay. Per-question distributions and means need five answers. Surveys have no automatically collected payment, salary or hiring evidence.
- Security/quality issue reports use category-based triage. Operator metrics aggregate reports, agent completion/token counts and source coverage. Agent usage is from persisted runs, and provider billing remains unavailable in this dashboard. Confirm system incidents and external monitoring from the operational runbook.

Users can opt in during signup or in Privacy settings. Withdrawal stops activity collection and deletes recorded events. Restore clears analytics events and consent because a backup may predate withdrawal. Independently submitted feedback remains available for account export and deletion. Run the 90-day prune command daily for activity and research records, and apply the approved backup retention schedule. [Runbook](operational-runbook.md) · [Privacy inventory](privacy-data-inventory.md)
