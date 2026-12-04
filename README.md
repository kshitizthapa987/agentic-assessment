# AI URL Shortener

AI URL Shortener is a  URL-shortening product with an AI-assisted engineering workflow.
The product can create and manage short links. The engineering side takes a written requirement,
breaks it into work, produces reviewable engineering artifacts, runs checks on generated code, and
waits for a human reviewer before a workflow is considered complete.


## What it includes

### URL shortener

- Create generated or custom short aliases.
- Add a title and optional expiration date.
- Use 301, 302, or 307 redirects.
- Track total clicks and clicks by day.
- Disable, re-enable, or delete links.
- Prevent unsafe destinations such as credential-bearing URLs and private network addresses.
- Use idempotency keys for safe retries when creating links.
- Detect conflicting updates with a version number.
- Use Redis for caching and rate limiting, while continuing to work when Redis is unavailable.
- Store reduced visitor information rather than raw request data.

### AI-assisted engineering workflow

- Accept greenfield, brownfield, ambiguous, and custom requirements.
- Turn a requirement into a normalized problem statement and acceptance criteria.
- Break the work into dependent tasks.
- Run independent stages in parallel when possible.
- Produce architecture, risk, implementation, test, security, documentation, and release artifacts.
- Run generated candidates in an isolated Docker environment.
- Require a reviewer at clarification, design, and final-release checkpoints.
- Keep the full history of attempts, decisions, artifacts, failures, and recovery actions.
- Retry temporary failures, fall back to a deterministic provider, stop safely on bad output, and
  roll back to a saved checkpoint when needed.

Generated code is saved as a review artifact. It is never copied into the host repository or
deployed automatically.

## How a workflow runs

```mermaid
flowchart TD
    Intake[Understand requirement] --> Normalize[Clarify intent]
    Normalize --> Decompose[Break down work]
    Decompose --> Architecture[Architecture]
    Decompose --> Risk[Risk review]
    Architecture --> Design[Design approval]
    Risk --> Design
    Design --> Implementation[Implementation proposal]
    Implementation --> Tests[Tests]
    Implementation --> Security[Security checks]
    Tests --> Documentation[Documentation]
    Security --> Documentation
    Documentation --> Release[Release checks]
    Release --> Final[Final approval]
```

The graph is stored in the database. A stage can run only after its predecessors are complete.
Architecture and risk can run independently. Tests and security can also run independently. If a
stage fails, the system keeps the evidence and stops rather than silently moving on.

The three scenarios are handled as follows:

- Greenfield starts with the standard workflow.
- Brownfield adds a read-only scan of the repository before work is decomposed.
- Ambiguous adds a clarification checkpoint before the work plan is accepted.

## Technology

- FastAPI and Python
- SQLAlchemy and Alembic
- PostgreSQL for the Compose setup
- SQLite for simple local development
- Redis for cache and rate limiting
- Ollama for local model execution
- Next.js and TypeScript for the dashboard
- Docker Compose for the complete local environment

## Run it with Docker

Requirements: Docker and Docker Compose.

From the repository root:

```bash
docker compose up --build
```

The first start downloads the local Ollama model and can take a few minutes. The `ollama-pull`
container exiting successfully is expected.

Open:

- Dashboard: http://localhost:3000
- API documentation: http://localhost:8000/docs
- Readiness check: http://localhost:8000/health/ready
- Metrics: http://localhost:8000/metrics

Stop the stack with:

```bash
docker compose down
```

## Access inside the application

The dashboard contains a **Choose access role** panel. It shows both local demo accounts, explains
what each account can do, lets you copy the token, and lets you sign in with one click.

| Account | Token | What it can do |
|---|---|---|
| Requester | `ai-url-requester-demo` | Create and manage links; start, revise, retry, and cancel workflows. |
| Reviewer | `ai-url-reviewer-demo` | Review evidence; approve or reject checkpoints; roll back workflows. |

These are local demonstration credentials, not production secrets. Replace them through environment
variables before sharing the application with anyone else.

## Trying the product

1. Open the dashboard.
2. Select **Choose access role** and use Requester access.
3. Open **Links** and select **Create link**.
4. Enter a destination URL and optional title, alias, expiration, and redirect type.
5. Copy the short URL, open it, and inspect its click count or daily analytics.
6. Disable or delete the link to see how lifecycle controls affect redirects.

## Trying the engineering workflow

1. Use Requester access.
2. Open **Workflows** and select **New workflow**.
3. Choose Greenfield, Brownfield, or Ambiguous.
4. Submit the requirement and open the workflow details.
5. Inspect the stages, dependency graph, generated artifacts, attempts, and evidence.
6. When the workflow pauses, choose Reviewer access from the access panel.
7. Review the evidence and approve or reject the checkpoint.
8. Continue until the final approval, then download the review bundle.

The requester who created a workflow cannot approve it. Ambiguous requirements also need a concrete
clarification before the work can continue.

## Local development

### Backend

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
DATABASE_URL=sqlite+aiosqlite:///./agentic.db .venv/bin/alembic upgrade head
PYTHONPATH=backend .venv/bin/uvicorn app.main:app --reload
```

### Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

### Worker and candidate sandbox

The Compose worker claims pending workflows from the database, renews its lease while work is
running, and recovers expired claims. Generated candidates are checked in a temporary Docker
container with no network, a non-root user, a read-only filesystem, dropped capabilities, and
resource limits.

## Validation

```bash
.venv/bin/ruff check backend
.venv/bin/pytest -q
cd frontend
npm run build
npm audit --omit=dev
```

Check the Compose file without starting services:

```bash
docker compose config --quiet
```

The real Docker sandbox tests are opt-in:

```bash
RUN_DOCKER_TESTS=1 .venv/bin/pytest -q backend/tests/test_sandbox.py
```

## Endpoints

Authenticated operators can use these read-only endpoints:

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/assessment/brownfield` | Inspect files, Python symbols, imports, routes, models, schemas, tests, and likely impacted files. |
| `POST /api/v1/assessment/artifact-quality` | Check generated source, tests, documentation, syntax, API signals, and secret safety. |
| `GET /api/v1/workflows/{id}/assessment` | Combine workflow state, scenario evidence, repository evidence, artifact checks, and release readiness. |

## Project structure

```text
backend/app/                 FastAPI application
backend/app/application/     Product use cases
backend/app/orchestration/   Workflow execution and candidate validation
backend/app/services/        Compatibility service exports
backend/alembic/             Database migrations
backend/tests/               API, product, workflow, recovery, and sandbox tests
frontend/app/                Next.js dashboard and workflow review screens
compose.yaml                 Local PostgreSQL, Redis, Ollama, API, worker, and web services
FINAL_ENGINEERING_SUMMARY.md Detailed engineering explanation and assessment notes
```
