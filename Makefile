.PHONY: install dev-backend dev-frontend test lint-frontend docker-up docker-down sync-meta

install:
	uv sync
	pnpm --dir frontend install

docker-up:
	docker compose -f docker/docker-compose.yaml up -d

docker-down:
	docker compose -f docker/docker-compose.yaml down

dev-backend:
	uv run uvicorn main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	pnpm --dir frontend dev

test:
	uv run pytest -q

lint-frontend:
	pnpm --dir frontend run lint && pnpm --dir frontend run build

sync-meta:
	uv run python -m app.scripts.sync_schema_metadata --dry-run
