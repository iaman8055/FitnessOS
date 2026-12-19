#!/usr/bin/env bash
# Build and (re)start FitnessOS on the VPS. Run from anywhere:  bash deploy/deploy.sh
#   --no-pull   deploy the code already on disk (skip git pull)
set -euo pipefail

cd "$(dirname "$0")/.."
COMPOSE=(docker compose -f deploy/compose.prod.yml --env-file deploy/.env)

if [[ ! -f deploy/.env ]]; then
  echo "deploy/.env is missing: cp deploy/.env.example deploy/.env and fill it in." >&2
  exit 1
fi

if [[ "${1:-}" != "--no-pull" ]]; then
  git pull --ff-only
fi

export APP_BUILD_ID="$(git rev-parse --short HEAD)"
echo "==> Building $APP_BUILD_ID"
"${COMPOSE[@]}" build

echo "==> Migrating and starting"
"${COMPOSE[@]}" up -d --remove-orphans

echo "==> Removing old images"
docker image prune -f >/dev/null

"${COMPOSE[@]}" ps
echo
echo "Logs:  ${COMPOSE[*]} logs -f api worker"
