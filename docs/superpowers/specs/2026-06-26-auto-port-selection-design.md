# Auto Port Selection Design

## Goal

Make daily startup resilient to local port conflicts by automatically selecting the next available port for the backend and frontend instead of failing immediately when `8000` or `5173` is occupied.

The default command should remain:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1
```

but the script should continue successfully by picking nearby free ports when the defaults are unavailable.

## Context

The current startup flow already supports:

- first-time initialization via `scripts/init-dev.ps1`
- daily startup via `scripts/start-dev.ps1`
- manual port overrides via `-BackendPort` and `-FrontendPort`
- backend health verification through `/healthz`

The remaining usability gap is that `start-dev.ps1` currently stops on port conflicts, even though this machine frequently has another process listening on `8000`.

## User Experience

The startup command should behave like this:

1. Try the requested backend port first.
2. If it is busy, probe the next port (`+1`) until an available port is found.
3. Do the same for the frontend, starting from its requested port.
4. Start both services on the actual selected ports.
5. Print both the requested and actual ports so the developer can see what changed.

Example:

- backend requested `8000`, actual `8001`
- frontend requested `5173`, actual `5174`

If no free port is found within the search range, the script should fail with a clear message that includes the attempted range.

## Port Selection Rules

### Backend

- default requested port: `8000`
- fallback strategy: probe sequentially upward
- max attempts: `20`
- effective range: `8000` through `8019`

### Frontend

- default requested port: `5173`
- fallback strategy: probe sequentially upward
- max attempts: `20`
- effective range: `5173` through `5192`

### Manual overrides

Manual flags remain supported:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1 -BackendPort 8010 -FrontendPort 5180
```

Their meaning changes slightly:

- `-BackendPort 8010` means “start probing from `8010`”
- `-FrontendPort 5180` means “start probing from `5180`”

They no longer mean “fail unless this exact port is free”.

## Implementation Approach

Add a reusable helper in `scripts/common.ps1` that finds the first free port in a sequential range.

Proposed helper behavior:

- input:
  - start port
  - label (`Backend` or `Frontend`)
  - max attempts
- output:
  - selected free port
- failure:
  - throw a message such as:
    - `Backend could not find a free port in range 8000-8019.`

`scripts/start-dev.ps1` should:

- resolve the actual backend port before starting `uvicorn`
- resolve the actual frontend port before starting the frontend dev server
- wire `run-frontend-dev.ps1` to the actual backend port so Vite proxies to the correct target
- print final URLs using the actual selected ports

## Output Expectations

If no port changes are needed, output can stay short:

- `Backend using requested port 8000.`
- `Frontend using requested port 5173.`

If auto-switching happens, output should make it obvious:

- `Backend requested port 8000 is occupied; using 8001 instead.`
- `Frontend requested port 5173 is occupied; using 5174 instead.`

The final summary should still print the actual URLs:

- `Frontend: http://127.0.0.1:5174`
- `Backend docs: http://127.0.0.1:8001/docs`
- `Backend health: http://127.0.0.1:8001/healthz`

## File Changes

### Modify

- `scripts/common.ps1`
  - add free-port discovery helper
- `scripts/start-dev.ps1`
  - use automatic port selection instead of immediate port-failure behavior
- `scripts/run-frontend-dev.ps1`
  - no behavioral redesign expected, but it must continue receiving the actual backend and frontend ports
- `README.md`
  - update startup docs to explain automatic fallback behavior

### No changes expected

- backend application code
- initialization workflow
- frontend source code

## Error Handling

The script should still fail fast in these cases:

- initialization state is missing
- infrastructure services cannot be started
- no free backend port is found in the configured range
- no free frontend port is found in the configured range

It should not fail fast just because the first-choice port is occupied.

## Verification

Implementation verification should prove:

1. default ports are used when available
2. backend automatically moves to the next free port when `8000` is busy
3. frontend automatically moves to the next free port when `5173` is busy
4. frontend proxy target follows the backend’s actual chosen port
5. the final output shows actual ports clearly
6. backend import and frontend build still pass

## Recommended Approach

Use deterministic sequential probing rather than random ports or stateful “last successful port” reuse.

Reasons:

- easier to reason about during debugging
- keeps behavior predictable between runs
- minimal code change on top of the current startup script
- directly matches the current manual override model
