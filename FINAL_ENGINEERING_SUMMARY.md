# AI URL Shortener — Engineering Summary

## 1. What I built

This project is a working URL shortener and an AI-assisted engineering workflow around it.

The URL shortener handles the product side of the assignment: creating short links, redirecting
visitors, tracking clicks, and managing link state.

The engineering workflow handles the software-development side: it accepts a written requirement,
clarifies it, breaks it into work, prepares engineering artifacts, checks generated code in an
isolated environment, and pauses for a person to review important decisions.

The important design choice is that the AI can prepare work but cannot quietly change the host
repository or release code. The result stays available as a versioned, reviewable bundle until a
reviewer accepts it.

## 2. How the system is organized

There are four main parts:

1. **Web application** — a Next.js dashboard used to create links and review engineering work.
2. **API** — a FastAPI service that owns validation, authentication, product operations, and
   workflow operations.
3. **Worker** — a background process that claims pending workflows and runs their stages.
4. **Storage and tools** — PostgreSQL, Redis, Ollama, and a Docker sandbox for checking generated
   candidates.

```mermaid
flowchart LR
    Person[Requester or reviewer] --> Web[Next.js dashboard]
    Web --> API[FastAPI API]
    API --> Links[Link application]
    API --> Workflow[Workflow application]
    Links --> Database[(PostgreSQL)]
    Links --> Cache[(Redis)]
    Workflow --> Database
    Workflow --> Model[Ollama]
    Workflow --> Fallback[Deterministic fallback]
    Workflow --> Sandbox[Docker sandbox]
```

The backend keeps the product operations separate from the workflow executor. Link behavior is
handled by `app.application.link_use_cases.LinkApplication`. The workflow behavior is handled by
the orchestration modules and persisted in the database.

## 3. URL-shortener design

### Create a link

```text
POST /api/v1/links
  → validate the destination and optional settings
  → check the idempotency key and alias
  → save the link and activity event
  → clear any cached alias
  → return the link
```

### Open a short link

```text
GET /{alias}
  → apply the redirect rate limit
  → check Redis, then PostgreSQL if needed
  → reject deleted, disabled, or expired links
  → record a click and increment the total
  → return the requested redirect status
```

### Product decisions

- Aliases are unique without regard to case.
- A caller can safely retry creation by sending the same `Idempotency-Key`.
- Updates use a version number, so an old screen cannot overwrite a newer change.
- Expired links return HTTP 410 instead of behaving like missing links.
- Destinations containing credentials, localhost, private IPs, or reserved addresses are rejected.
- Redis improves lookup speed but is not required for correctness.
- Click information is reduced and hashed before it is stored.
- Deleted links are kept as database records for history but no longer redirect.

## 4. Engineering workflow

Every workflow is stored as a directed graph. A task is runnable only when all of its predecessors
have completed.

```mermaid
flowchart TD
    Intake[Understand requirement] --> Normalize[Clarify intent]
    Normalize --> Decompose[Break down work]
    Decompose --> Architecture[Architecture]
    Decompose --> Risk[Risk review]
    Architecture --> Design[Design approval]
    Risk --> Design
    Design --> Work[Capability work]
    Work --> Implementation[Implementation proposal]
    Implementation --> Tests[Tests]
    Implementation --> Security[Security checks]
    Tests --> Documentation[Documentation]
    Security --> Documentation
    Documentation --> Release[Release checks]
    Release --> Final[Final approval]
```

The graph deliberately contains both sequential and parallel work. Architecture and risk can run
at the same time. Tests and security can run at the same time. Documentation waits for both test
and security results. The final checkpoint waits for release evidence.

The database stores the run, task states, dependency edges, artifacts, attempts, approvals,
decisions, checkpoints, and policy results. This means the current state does not depend on an
in-memory worker or on the model remembering what happened earlier.

### Requirement handling

The normalization stage turns free text into:

- the engineering problem;
- the actors involved;
- constraints and assumptions;
- accepted capabilities;
- acceptance criteria; and
- questions that still need an answer.

The decomposition stage creates one work item for each accepted capability. The application checks
that the work items cover the accepted capabilities exactly and that their dependencies are valid
before installing them into the graph.

### Context between stages

Each stage receives the relevant outputs from its predecessors. The run also carries the normalized
requirement, scenario, revision, and repository evidence. Every saved artifact includes its version
and content hash, so a reviewer can see which output was used for a decision.

## 5. The three required scenarios

### Greenfield

Example requirement:

> Build a URL shortener with custom aliases and daily click analytics.

The workflow starts from the standard graph. It produces a normalized requirement, a work plan,
architecture and risk outputs, an implementation candidate, executable tests, security checks,
documentation, and release evidence.

### Brownfield

Example requirement:

> Add expiring links while preserving the existing redirect behavior.

Before decomposition, the application performs a bounded read-only repository scan. It reports:

- files inspected;
- Python symbols and imports;
- API route declarations;
- model and schema indicators;
- test and configuration files;
- likely impacted files; and
- data flows that need review.

The scan is static and bounded. It does not execute the repository and it does not modify source
files. Its limitations are included in the resulting evidence.

### Ambiguous

Example requirement:

> Make shortened links smarter and safer.

The workflow identifies that this is not specific enough to implement safely. It pauses at a
clarification checkpoint. The reviewer must provide a measurable clarification before work is
decomposed. A vague clarification is rejected and the workflow stays stopped.

## 6. AI providers and generated code

The provider interface supports two implementations:

- Ollama for local AI-generated output.
- A deterministic provider that produces repeatable contract-safe output when Ollama is unavailable
  or returns invalid data.

Model output is treated as untrusted input. Before it can move forward, the application checks:

- required fields and output shapes;
- generated file paths;
- duplicate files;
- file size limits;
- Python syntax;
- likely secrets;
- generated tests; and
- candidate-specific validation evidence.

The generated candidate is then checked in a temporary Docker container with:

- no network access;
- non-root execution;
- a read-only filesystem;
- dropped capabilities;
- CPU and memory limits; and
- a time limit.

The host repository is mounted read-only for brownfield inspection. Generated code is not copied
back into it.

## 7. Human review and recovery

There are three human checkpoints:

1. Clarification for ambiguous requirements.
2. Design approval after architecture and risk work.
3. Final approval after implementation, tests, security, documentation, and release checks.

The person who creates a workflow cannot approve that same workflow. The dashboard shows the
evidence hash associated with a checkpoint. If the evidence changes, the old approval cannot be
used.

The workflow supports the following recovery paths:

- **Retry** — rerun failed retryable work within a bounded attempt budget.
- **Fallback** — use the deterministic provider when the AI provider is unavailable or invalid.
- **Safe stop** — stop the run and preserve the failure reason and evidence.
- **Cancel** — invalidate the current worker generation and prevent late results from being saved.
- **Replan** — revise the requirement and reset only the affected downstream work.
- **Rollback** — restore the requirement, graph, task outputs, and artifact set from a checkpoint.
- **Lease recovery** — stop work whose worker lease expired and require an explicit retry.

## 8. Security and data handling

The product and workflow have different security concerns.

For short links:

- destination validation blocks credentials and private network targets;
- rate limiting reduces redirect abuse;
- visitor data is hashed or reduced;
- link updates use optimistic concurrency; and
- management routes require authentication.

For generated engineering work:

- requirements, comments, and generated files are scanned for likely secrets;
- generated paths are restricted to an allowlist;
- candidates run without network access;
- generated files are not applied to the host checkout;
- approval decisions are tied to artifact and graph hashes; and
- audit records include the actor, action, result, and correlation ID.

## 9. Observability and reliability

The application records:

- request correlation IDs;
- structured application logs;
- workflow stage attempts and durations;
- provider used for each attempt;
- artifact hashes and revisions;
- approval and decision history;
- checkpoint history;
- policy results; and
- worker recovery events.

The API exposes Prometheus counters and histograms for HTTP traffic, workflow outcomes, task
attempts, recovery actions, and workflow duration. The workflow metrics endpoint also calculates:

- success rate;
- retry count and frequency;
- rollback count and frequency;
- average completed-workflow latency; and
- mean time from a failed attempt to completion when recovery occurred.

## 10. Testing approach

The backend tests cover:

- link creation and duplicate aliases;
- idempotent creation;
- redirects and analytics;
- expiration and disabled links;
- version conflicts;
- authentication and role restrictions;
- greenfield, brownfield, and ambiguous workflows;
- approval checkpoints;
- provider fallback and failed retries;
- cancellation fencing;
- exclusive execution claims;
- replanning and stale artifacts;
- rollback and checkpoint restoration;
- artifact quality checks; and
- sandbox isolation and failure behavior.

The sandbox tests are opt-in because they require Docker. The frontend is built separately with
Next.js and the Compose file is checked independently before services are started.

## 11. Main trade-offs

### Deterministic fallback instead of always requiring an AI model

This makes the demo repeatable and lets the workflow show its behavior when the model is down. The
trade-off is that the fallback is a controlled example rather than a general-purpose engineer.

### Proposal bundle instead of automatic repository changes

This greatly reduces the chance of an unsafe or surprising change. The trade-off is that a human
still needs to review and apply an accepted change outside this prototype.

### PostgreSQL and Redis in Compose, SQLite for local development

The Compose setup is closer to a production shape, while SQLite makes quick local work easier. The
trade-off is that SQLite does not reproduce every PostgreSQL behavior.

## 13. How to run it

From the repository root:

```bash
docker compose up --build
```

Then open:

- http://localhost:3000 for the dashboard;
- http://localhost:8000/docs for the API;
- http://localhost:8000/health/ready for readiness; and
- http://localhost:8000/metrics for Prometheus metrics.

The dashboard contains the local requester and reviewer credentials in the **Choose access role**
panel, along with a plain-language description of what each role can do.

