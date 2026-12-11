#!/usr/bin/env bash
# Équivalent portable de `make check` pour les hôtes sans GNU make (Windows/Git Bash).
# Nécessite la pile docker compose démarrée (services db, redis, api).
set -euo pipefail

cd "$(dirname "$0")/.."
compose() { docker compose -f docker-compose.yml "$@"; }

echo "==> ruff check"
compose exec -T api ruff check app migrations scripts tests

echo "==> ruff format --check"
compose exec -T api ruff format --check app migrations scripts tests

echo "==> alembic check"
compose exec -T api alembic check

echo "==> vérification d'un seul head"
heads=$(compose exec -T api alembic heads | grep -c "(head)" || true)
if [ "$heads" -ne 1 ]; then
  echo "Erreur : $heads têtes Alembic détectées (une seule attendue)." >&2
  exit 1
fi

echo "==> pytest"
compose exec -T api pytest -q
