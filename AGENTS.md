# Repository Guidelines

## Project Structure

- `src/nextmove_ai/` contains the Python CLI, FastAPI app, MCP server, and domain packages. Alembic revisions live in `src/nextmove_ai/storage/migrations/versions/`.
- `apps/web/` contains the Next.js app. Routes live in `app/`, shared UI in `components/`, API clients in `lib/`, and static assets in `public/`.
- Backend tests live in `tests/` and frontend tests in `apps/web/tests/`. Use `docs/` for architecture and API contracts, `evaluation/` for benchmarks, and `deploy/` for deployment configuration.

## Build and Run Locally

- Use Python 3.12 and run `uv sync --locked --extra api` to install backend dependencies.
- Copy `.env.example` to `.env` and configure it locally. Run `docker compose up -d --wait postgres redis` and `uv run --locked --extra api --env-file .env nextmove db migrate` to start dependencies and apply migrations.
- Start FastAPI with `uv run --locked --extra api --env-file .env uvicorn nextmove_ai.api.app:app --port 8000`. Keep credentials in local environment files.
- In `apps/web/`, use Node.js 24 and pnpm 12.28.0. Configure `.env.local` from `.env.example`, then run `pnpm install --frozen-lockfile` and `pnpm dev`. Run `pnpm build` and `pnpm start` for a production preview.

## Style and Naming

Use four spaces and `snake_case` for Python modules and functions. Run `uv run --locked ruff check .` and `uv run --locked ruff format --check .`. In TypeScript, follow surrounding formatting, use kebab-case component filenames and PascalCase component exports, and run `pnpm lint` and `pnpm typecheck`. After API schema changes, run `pnpm generate:api` against the local API.

## Testing

Run `uv run --locked pytest` for backend `test_*.py` files. For integration tests, set `NEXTMOVE_TEST_DATABASE_URL` to a PostgreSQL database that permits temporary schemas and add the `api` and `applications` extras. Install Playwright Chromium for browser tests. In `apps/web/`, run `pnpm test` for Vitest `*.test.ts` files and `pnpm test:e2e` for Playwright `*.spec.ts` files against the running app.

## Commits and Pull Requests

Match the short, descriptive subjects in Git history, such as “Update NextWork AI beta hero.” In pull requests, explain the user-facing change, list verification commands, and link the issue when available. Include screenshots for visible changes and call out migrations or configuration changes.
