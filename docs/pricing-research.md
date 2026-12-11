# Pricing and cost research

Pricing pages checked 12 December 2026 IST. Local tests used disposable Docker services and synthetic data. No hosted resources, model use or search API purchases were made for this phase. Consequently there are no hosted invoices or real per-user operating costs. Earlier controlled engineering tests provide latency and resource observations, not costs at these participant counts. [Phase 19 measurements](phase19-production-engineering.md)

## Monthly planning cases

Use 8 GiB compute for the small pilot, 16 GiB for an expanded test and two 16 GiB instances for the largest scenario. Treat all placements as assumptions to test. Database, Redis, embeddings and deterministic compute share the quoted capacity. Separate dedicated storage, database and worker plans require an updated estimate. Assume six transactional emails per monthly active user and no unapproved data license, search API, hosted LLM or browser submission use.

| Monthly active users | Compute | Backups | Email projection | Infrastructure subtotal | Support assumption |
| ---: | ---: | ---: | ---: | ---: | --- |
| 20 | $48 | $5 | $0 for 120 messages if within daily free cap | $53 | 4 hours/month |
| 100 | $48 | $5 | $0 for 600 if within daily free cap | $53 | 10 hours/month |
| 500 | $96 | $5 | $20 for 3,000 with burst headroom | $121 | 25 hours/month |
| 1,000 | $192 | $5 | $20 for 6,000 | $217 | 50 hours/month |

Amounts exclude domain, taxes, exchange, monitoring labour, approved data licenses and usage overages. Free-cap monitoring is a planning assumption. Browser fixture checks run only in testing. Object storage is for encrypted backups. Dedicated database, paid monitoring, licensed data and hosting region require operator review. Billable embedding/LLM scenario formula is requests × cost per request plus embedding refresh × price per unit. Track measured tokens and actual provider pricing before enabling it. For support, multiply the scenario hours by the agreed loaded hourly cost. [Droplet pricing](https://www.digitalocean.com/pricing/droplets) · [Spaces pricing](https://docs.digitalocean.com/products/spaces/details/pricing/) · [Resend plans](https://www.resend.com/pricing?product=transactional)

## Pricing experiments

- Test a free student tier for source-backed discovery, trust and reviewed evidence with reasonable usage caps.
- Compare optional usage-based hosted analysis against a student subscription at proposal-only ₹99, ₹199 and ₹299 per month. Randomize price order and ask what the participant would give up to buy the product. Keep the research choice hypothetical and record a distinct “would not pay” option.
- Test a university-funded cohort and institutional career-services pilot separately. Ask for procurement, accessibility, student privacy and outcome reporting requirements. Share aggregate institutional data only with appropriate approvals.
- Competitor automation pricing is a reference for the value of convenience. It is not evidence that students will pay for this product. No payments, price selection, respondent willingness or revenue have been recorded. [Competitor prices and limits](competitive-analysis.md)
