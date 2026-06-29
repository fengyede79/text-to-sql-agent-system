# Dev Bootstrap Design

## Goal

Provide a reliable developer workflow for this repository with:

- a one-time initialization flow that prepares dependencies and metadata indexes
- a daily startup flow that assumes initialization is already done
- Windows-friendly commands that avoid the current `fastapi dev` encoding failure

The result should let a developer initialize once, then start the project quickly on later runs without rebuilding metadata every time.

## Context

The current repository already contains:

- backend code started from [main.py](/E:/agent/my%20agent/main.py:1)
- frontend code under [frontend](/E:/agent/my%20agent/frontend:1)
- Docker infrastructure in [docker/docker-compose.yaml](/E:/agent/my%20agent/docker/docker-compose.yaml:1)
- metadata bootstrap logic in [app/scripts/build_meta_knowledge.py](/E:/agent/my%20agent/app/scripts/build_meta_knowledge.py:1)

Current problems discovered during validation:

1. `uv run fastapi dev main.py` fails on this Windows environment because the CLI prints emoji and triggers `UnicodeEncodeError` under the default GBK console encoding.
2. The frontend assumes a global `pnpm` installation, but this machine only guarantees `corepack`.
3. Initialization and daily startup are mixed together in the documentation, which makes it easy to rerun expensive metadata-building steps unnecessarily.
4. There is no local project state that records whether first-time initialization has already succeeded.

## Non-Goals

This work will not:

- change the business query flow
- redesign the LangGraph workflow
- change storage schemas in MySQL, Elasticsearch, or Qdrant
- attempt to make the entire workflow cross-platform beyond keeping command choices conservative

## Developer Experience

The workflow is split into two scripts:

### 1. First-time initialization

Entry point: `scripts/init-dev.ps1`

Responsibilities:

- validate required tools are available: `uv`, `docker`, `node`, `corepack`
- run `uv sync`
- run `corepack pnpm install` in the frontend
- ensure Docker services are up
- wait for dependent services to become reachable
- validate that `.env` exists and exposes `LLM_API_KEY`
- run metadata initialization with `uv run python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml`
- write a local state file to `.codex/dev-state.json`

This script is intentionally allowed to be slower because it covers setup and index creation.

### 2. Daily startup

Entry point: `scripts/start-dev.ps1`

Responsibilities:

- confirm the initialization state file exists
- if missing, stop with a clear message telling the developer to run `scripts/init-dev.ps1`
- ensure Docker services are running
- start the backend with `uvicorn`, not `fastapi dev`
- start the frontend with `corepack pnpm dev`
- support optional backend-only or frontend-only startup flags
- detect obvious port conflicts before starting processes
- print stable local URLs for the backend docs and frontend app

This script should optimize for repeatable daily use and short feedback loops.

## File Layout

### New files

- `scripts/common.ps1`
  - shared helper functions for command checks, HTTP waits, port checks, process launch, and status messages
- `scripts/init-dev.ps1`
  - first-time setup orchestration
- `scripts/start-dev.ps1`
  - repeatable daily startup orchestration
- `.codex/dev-state.json`
  - created at runtime, not committed

### Updated files

- `.gitignore`
  - ignore `.codex/`
- `README.md`
  - split setup docs into first-time initialization and daily startup
- `frontend/README.md`
  - update frontend commands to prefer `corepack pnpm`

### Optional backend change

- `main.py`
  - only if verification shows a dedicated `/healthz` endpoint materially improves orchestration reliability

The default implementation should avoid backend code changes unless runtime validation shows that probing `/docs` is too fragile.

## State File Contract

The state file at `.codex/dev-state.json` is a local marker for successful initialization.

Proposed shape:

```json
{
  "initializedAt": "2026-06-26T04:00:00Z",
  "python": "3.14.5",
  "frontendPackageManager": "pnpm",
  "metadataConfig": "conf/meta_config.yaml"
}
```

This file is intentionally lightweight. It is not the source of truth for remote services; it is only used to distinguish first-time setup from normal startup.

## Health and Readiness Strategy

The orchestration should distinguish between “container started” and “service usable”.

Checks should include:

- MySQL reachable on `127.0.0.1:3306`
- Elasticsearch reachable on `http://127.0.0.1:9200`
- Qdrant reachable on `http://127.0.0.1:6333`
- Embedding service reachable on `http://127.0.0.1:8081`

For the backend startup script:

- prefer port availability checks before launching `uvicorn`
- after launch, verify the backend responds on the configured host and port

For the frontend startup script:

- ensure dependencies exist before launching Vite

## Error Handling

The scripts should fail early with actionable messages.

Examples:

- missing `LLM_API_KEY` -> instruct the developer to create or update `.env`
- missing initialization state -> instruct the developer to run `scripts/init-dev.ps1`
- occupied port 8000 -> instruct the developer to stop the existing backend or choose backend-only/frontend-only mode appropriately
- failed dependency check -> identify the missing command by name

The scripts should not silently continue past failed readiness checks.

## Testing and Verification

Implementation verification should cover:

1. initialization script runs end-to-end on the current workspace without modifying application behavior
2. startup script launches the backend successfully using `uvicorn`
3. startup script launches the frontend successfully using `corepack pnpm`
4. startup script refuses to proceed when initialization state is absent
5. documentation matches the final command paths exactly

Where feasible, PowerShell helper functions should be written so they can be tested indirectly by script behavior rather than by introducing a separate testing harness.

## Recommended Approach

Use PowerShell orchestration rather than a Python launcher.

Reasons:

- it matches the current Windows development environment
- it can call `uv`, `docker`, and `corepack` directly with minimal glue
- it keeps process spawning and terminal behavior close to how the developer already works
- it solves the immediate workflow problem with less code than introducing a new Python CLI

## Open Decisions Resolved

- Initialization and daily startup are separate flows.
- `uvicorn` replaces `fastapi dev` as the default backend startup path.
- `corepack pnpm` replaces raw `pnpm` in scripted and documented flows.
- A local state file under `.codex/` is the approved mechanism for tracking successful first-time setup.
- A dedicated backend health route is optional, not required by default.
