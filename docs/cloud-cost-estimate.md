# Private beta cloud cost estimate

USD monthly planning estimates checked on 10 December 2026 IST. Prices are before tax, currency conversion, domain registration, transactional email, model usage, excess transfer and paid monitoring. Assume one small cohort, one web/API stack, one worker, local Redis and a single region. The paid infrastructure and domain have not been provisioned.

| Candidate | Service layout | Illustrative base cost |
| --- | --- | --- |
| DigitalOcean Bengaluru | 8 GiB basic Droplet running Compose and host HTTPS, self-managed local PostgreSQL and Redis, encrypted backups on Spaces with a separately scoped identity | $48 compute + $5 storage = $53/mo |
| DigitalOcean alternative | 4 GiB Droplet for web/API/workers/Redis and entry managed PostgreSQL in an available nearby region, encrypted export to object storage | $24 compute + managed database from about $15 + $5 storage = $44/mo. Verify plan RAM, connection limits, vector extension and region availability. Measure before selecting the smaller app host. |
| Hetzner Singapore | CPX32 for the complete Compose stack, external backup object storage | $57.99 compute + illustrative $5 independent storage = $62.99/mo plus public IPv4 if used. Verify processor location and approved data transfer before selection. |

Start planning with the Bengaluru 8 GiB option given the local container ceilings and the database recovery exercise. Verify provider regions and data terms for both live data and backup objects. Run a separate staging project with synthetic identities and independent credentials. Do not expose Redis, PostgreSQL or MCP. Use Caddy and DNS validation for HTTPS, provider firewall rules and a tightly restricted administrator path. Keep database encryption keys separate from backup-store credentials, with an offline recovery copy and practice restore. Use a private monitoring path plus an approved HTTPS uptime checker and budgeting alerts. Keep hosted model use off at launch until per-run, daily and provider-side spend controls are tested.

[DigitalOcean Droplet pricing](https://www.digitalocean.com/pricing/droplets) · [Managed database pricing](https://www.digitalocean.com/pricing/managed-databases) · [Spaces pricing](https://docs.digitalocean.com/products/spaces/details/pricing/) · [Hetzner virtual server price table](https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/)
