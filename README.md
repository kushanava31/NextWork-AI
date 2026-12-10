<h1 align="center">NextWork AI</h1>

<p align="center"><strong>A career workspace for early-career engineers in India.</strong></p>

<p align="center">
  Discover opportunities, see how your skills match, and manage applications in one place.
</p>

<p align="center">
  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-24292f?style=flat-square&amp;logo=nextdotjs&amp;logoColor=white">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-24292f?style=flat-square&amp;logo=typescript&amp;logoColor=white">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python%203.12-24292f?style=flat-square&amp;logo=python&amp;logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-24292f?style=flat-square&amp;logo=fastapi&amp;logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-24292f?style=flat-square&amp;logo=postgresql&amp;logoColor=white">
</p>

<p align="center">
  <a href="#product">Product</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#run-locally">Run locally</a> ·
  <a href="#documentation">Documentation</a>
</p>

<p align="center">
  <a href="docs/screenshots/dashboard.png"><img src="docs/screenshots/dashboard.png" width="100%" alt="NextWork AI dashboard showing recommended roles, a daily briefing, recent applications, and assistant activity for a demo account"></a>
</p>

<p align="center"><sub>Dashboard · Captured from the running app with synthetic demo data</sub></p>

## Product

NextWork AI brings the early-career job search into one workspace. It helps students, recent graduates, and early-career professionals trace opportunities back to their sources, understand the evidence behind a match, and decide what to learn or apply for next.

| Workflow | What you can do |
| --- | --- |
| **Opportunity discovery** | Search internships and early-career roles from configured Greenhouse, Lever, and Ashby boards. Review listing freshness, original posting links, eligibility, and trust signals. |
| **Career intelligence** | Review skill evidence from projects and uploaded documents. Compare your profile with requirements observed in a sample of listings, see fit explanations, and explore projects to close gaps. |
| **Career agent** | Research roles, opportunities, and skill gaps through a local workflow. Inspect the tools used and follow cited evidence back to the underlying listings. |
| **Application workspace** | Prepare and review a private draft, continue on the employer’s portal, and explicitly record what you submitted. Review the same records in table or Kanban view. |

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/screenshots/landing.png"><img src="docs/screenshots/landing.png" width="100%" alt="NextWork AI public homepage and product overview"></a><br>
      <strong>Public landing page</strong>
    </td>
    <td width="50%" valign="top">
      <a href="docs/screenshots/opportunity-discovery.png"><img src="docs/screenshots/opportunity-discovery.png" width="100%" alt="Opportunity search with role, location, and listing filters and synthetic results"></a><br>
      <strong>Opportunity discovery</strong>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/screenshots/career-intelligence.png"><img src="docs/screenshots/career-intelligence.png" width="100%" alt="Career market intelligence showing a synthetic backend engineering sample and a chart of required skills"></a><br>
      <strong>Career intelligence</strong>
    </td>
    <td width="50%" valign="top">
      <a href="docs/screenshots/career-agent.png"><img src="docs/screenshots/career-agent.png" width="100%" alt="Completed career assistant research turn showing observed tool activity and source evidence"></a><br>
      <strong>Career agent</strong>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/screenshots/application-workspace.png"><img src="docs/screenshots/application-workspace.png" width="100%" alt="Application workspace with company and state filters and a table of synthetic application drafts"></a><br>
      <strong>Application workspace</strong>
    </td>
    <td width="50%"></td>
  </tr>
</table>

## Architecture

The browser talks to a same-origin Next.js backend for frontend. FastAPI exposes the Python domain services, with PostgreSQL as the system of record. The career agent reads scoped data through MCP and returns tool events to the workspace over server-sent events.

```mermaid
flowchart LR
    accTitle: NextWork AI architecture
    accDescr: The browser reaches Python services through Next.js and FastAPI. PostgreSQL stores application data, and the career agent uses local MCP tools.
    Browser["Browser"] <-->|"Session and SSE"| Web["Next.js web app and API proxy"]
    Web <-->|"Authenticated API"| API["FastAPI"]
    API --> Core["Python services"]
    Core --> DB[("PostgreSQL and pgvector")]
    ATS["Public ATS job boards"] -->|"Catalogue ingestion"| Core
    API --> Agent["Career agent"]
    Agent -->|"Read-only tools"| MCP["Local MCP server"]
    MCP --> Core
    Worker["Optional Celery worker and scheduler"] <--> Redis[("Redis")]
    Worker --> Core
    classDef default fill:transparent,stroke:#8c959f,stroke-width:1px
    linkStyle default stroke:#8c959f
```

| Layer | Technologies |
| --- | --- |
| Web | Next.js App Router, React, TypeScript, Tailwind CSS, TanStack Query |
| API and domain | Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Data and ranking | PostgreSQL, pgvector, scikit-learn, optional local embeddings |
| Agent and background jobs | Model Context Protocol (MCP), server-sent events, Celery, Redis |
| Development and testing | uv, pnpm, Docker Compose, pytest, Vitest, Playwright |

## Run locally

Use Python 3.12, [uv](https://docs.astral.sh/uv/getting-started/installation/), a standalone Node.js 24 installation, pnpm 11.25.0, Docker Compose, and OpenSSL.

### 1. Start the API

From the repository root, install the locked dependencies and start PostgreSQL and Redis. The catalogue starts empty. The import command loads the configured public job boards.

```sh
uv python install 3.12
uv sync --locked --extra api
test -e .env || cp .env.example .env
docker compose up -d --wait postgres redis
uv run --locked --extra api --env-file .env nextmove db migrate
uv run --locked --extra api --env-file .env nextmove db import
uv run --locked --extra api --env-file .env uvicorn nextmove_ai.api.app:app \
  --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

### 2. Start the web app

In a separate terminal, create the web environment file if needed. Generate and set the session key once per checkout and keep it private.

```sh
cd apps/web
test -e .env.local || cp .env.example .env.local
openssl rand -base64 32
# Set NEXTMOVE_WEB_SESSION_KEY in .env.local to the generated value.
pnpm install --frozen-lockfile
pnpm dev --hostname 127.0.0.1
```

Open the [public site](http://127.0.0.1:3000/) or the [local API explorer](http://127.0.0.1:8000/docs).

### 3. Open the private workspace

For a fresh local account, create a profile from the repository root and issue a short-lived token. For an existing profile, reuse its UUID. Select **Operator access token** on the [local sign-in page](http://127.0.0.1:3000/login) and enter the token privately.

```sh
PROFILE_UUID="$(uv run --locked --extra api --env-file .env python -c \
  'from nextmove_ai.profile.service import create_user; from nextmove_ai.storage.database import open_database; print(create_user(open_database()))')"
uv run --locked --extra api --env-file .env python -m nextmove_ai.api.tokens "$PROFILE_UUID" --hours 24
```

## Security boundaries

- **Private workspace.** The web app keeps the API bearer credential inside an encrypted, HttpOnly session cookie and checks the origin of writes. FastAPI derives the account from the credential and scopes private records to that owner.
- **Local agent by default.** The local workflow uses read-only, account-scoped MCP tools and makes zero model-provider requests. Hosted reasoning requires operator configuration and explicit consent for the turn.
- **Applicant-controlled submissions.** Real applications are completed on the employer’s portal. The workspace tracks applicant-reported outcomes separately from employer confirmations. Browser submission exercises use local fixtures.
- **Sensitive documents.** PDF ingestion stores extracted text, evidence, and a digest. Original PDF bytes stay with the caller. Keep local configuration files, access tokens, and application previews private.

## Documentation

| Guide | Contents |
| --- | --- |
| [Developer guide](docs/developer-guide.md) | CLI workflows, profiles, ranking, MCP setup, integrations, and tests |
| [Backend architecture](docs/architecture.md) · [Frontend architecture](docs/frontend-architecture.md) | Domain services, web routes, data flows, and implementation boundaries |
| [API reference](docs/api.md) · [Model providers](docs/model-provider-architecture.md) | Authentication, endpoints, agent streams, and provider configuration |
| [Deployment guide](docs/deployment.md) · [Release clearance](docs/release-clearance.md) | Private beta operations and release gates |
| [Recommendation model card](docs/recommendation-model-card.md) · [Evaluation](evaluation/README.md) | Ranking signals, evaluation methods, and known limitations |

## Author

Built by [Kushanavaaa (@kushanava31)](https://github.com/kushanava31).
