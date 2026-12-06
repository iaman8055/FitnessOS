#!/usr/bin/env bash
# FitnessOS developer commands (macOS/Linux/Git Bash). Windows PowerShell: .\scripts\dev.ps1
set -euo pipefail
cd "$(dirname "$0")/.."
export COREPACK_ENABLE_DOWNLOAD_PROMPT=0
pnpm() { corepack pnpm "$@"; }

case "${1:-help}" in
  setup)
    [ -f .env ] || { cp .env.example .env; echo "Created .env from .env.example - change the passwords."; }
    [ -f backend/.env ] || { cp backend/.env.example backend/.env; echo "Created backend/.env"; }
    (cd backend && uv sync)
    (cd frontend && pnpm install) ;;
  up)       docker compose up -d --build && docker compose ps ;;
  infra)    docker compose up -d postgres redis storage migrate ;;
  down)     docker compose down ;;
  logs)     docker compose logs -f --tail 200 ;;
  migrate)  docker compose run --rm migrate ;;
  revision) docker compose run --rm migrate alembic revision --autogenerate -m "${2:?message required}" ;;
  seed-demo) docker compose run --rm migrate python -m app.scripts.seed_demo ;;
  create-admin)
    docker compose run --rm -it migrate python -m app.scripts.create_platform_admin       --email "${2:?email required}" --name "${3:?name required}" ;;
  api)      (cd backend && uv run uvicorn app.main:app --reload --port 8000) ;;
  web)      (cd frontend && pnpm dev) ;;
  lint)
    (cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests)
    (cd frontend && pnpm lint && pnpm typecheck) ;;
  test)
    (cd backend && uv run pytest -q)
    (cd frontend && pnpm test) ;;
  test-integration) docker compose exec -T -e FOS_INTEGRATION=1 api pytest -q -p no:cacheprovider ;;
  e2e)      (cd frontend && pnpm e2e) ;;
  typegen)
    (cd backend && uv run python -m app.scripts.export_openapi openapi.json)
    (cd frontend && pnpm typegen) ;;
  *)
    cat <<'EOF'
FitnessOS dev commands:
  setup             create .env files, install backend + frontend dependencies
  up | down | logs  full Docker stack (http://localhost:8080)
  infra             only postgres, redis, storage (+ migrations) for host-side development
  api | web         run API (port 8000) / Next.js (port 3000) on the host with hot reload
  migrate           apply migrations          revision <msg>  autogenerate a migration
  seed-demo         demo gyms + one account per role (dev only)
  create-admin <email> <name>   create/promote a platform admin (prompts for password)
  lint | test       all linters / unit tests  test-integration  backend tests against the stack
  e2e               Playwright against the stack
  typegen           export OpenAPI and regenerate frontend API types
EOF
    ;;
esac
