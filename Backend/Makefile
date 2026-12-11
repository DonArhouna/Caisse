.PHONY: up down logs restart run reset-password migrate migrate-down migrate-revision migrate-current seed test cov lint fmt check check-migrations db-shell app-role backup-dev smoke venv install freeze

# ===================
# Environnement
# ===================

compose := docker compose
compose_file := docker-compose.yml
POSTGRES_USER ?= casse_user
POSTGRES_DB ?= casse_pos
APP_DB_PASSWORD ?= casse_app_pass
SMOKE_API_URL ?= http://127.0.0.1:8090

# ===================
# Environnement virtuel Python
# ===================

VENV := .venv
PYTHON := $(VENV)/Scripts/python
PIP := $(VENV)/Scripts/pip

# ===================
# Conteneurs
# ===================

up:
	@$(compose) -f $(compose_file) up --build -d

down:
	@$(compose) -f $(compose_file) down

logs:
	@$(compose) -f $(compose_file) logs -f

restart:
	@$(compose) -f $(compose_file) restart

# Détache le serveur de dev local (sans Docker) avec rechargement sur le code app.
# Usage : make run  (il faut .env et les dépendances installées : make install)
run:
	@echo "Démarrage local sur http://localhost:8000 (reload sur app/)..."
	uvicorn app.main:app --reload --reload-dir app --host 127.0.0.1 --port 8000

# Réinitialise le mot de passe d'un compte (hors API) :
#   make reset-password EMAIL=admin@caisse.local NEW_PASSWORD='...'
# Les variables sont passées au script scripts/reset_password.py.
reset-password:
	@$(compose) -f $(compose_file) exec -T -e RESET_EMAIL=$(EMAIL) -e RESET_NEW_PASSWORD=$(NEW_PASSWORD) api python scripts/reset_password.py

# ===================
# Base de données
# ===================

db-shell:
	@$(compose) -f $(compose_file) exec db psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)

# Crée le rôle applicatif `casse_app` hors migration (mot de passe via variable).
app-role:
	@$(compose) -f $(compose_file) exec -T db psql -U $(POSTGRES_USER) -d $(POSTGRES_DB) \
		-v app_password='$(APP_DB_PASSWORD)' < scripts/create_app_role.sql

# Sauvegarde la base de dev avant une migration (format custom pg_dump).
backup-dev:
	@mkdir -p backups
	@$(compose) -f $(compose_file) exec -T db pg_dump -U $(POSTGRES_USER) -d $(POSTGRES_DB) \
		--format=custom > backups/dev-$$(date +%Y%m%d-%H%M%S).dump
	@echo "Sauvegarde écrite dans backups/"

# ===================
# Migrations
# ===================

migrate:
	$(compose) -f $(compose_file) exec api alembic upgrade head

migrate-down:
	$(compose) -f $(compose_file) exec api alembic downgrade -1

migrate-revision:
	$(compose) -f $(compose_file) exec api alembic revision --autogenerate -m "$(msg)"

migrate-current:
	$(compose) -f $(compose_file) exec api alembic current

# Vérifie que les modèles et les migrations sont synchronisés (aucun écart).
check-migrations:
	$(compose) -f $(compose_file) exec -T api alembic check

# ===================
# Seed (facultatif)
# ===================

seed:
	$(compose) -f $(compose_file) exec api python -m scripts.seed

# Reconstruit la base de TEST depuis la chaîne de migrations (jamais la dev).
rebuild-test-db:
	$(compose) -f $(compose_file) exec -T -e TEST_DB=${TEST_DB:-casse_pos_test} api python scripts/rebuild_test_db.py

# Vérifie la chaîne de migrations sur une base de test propre (jamais la dev).
check-migrations-db:
	$(compose) -f $(compose_file) exec -T -e TEST_DB=${TEST_DB:-casse_pos_test} api python scripts/check_migrations.py

# ===================
# Tests
# ===================

# Smoke HTTP contre l'API DE TEST (port 8090, base `casse_pos_test`) :
# détecte un GRANT manquant avec le rôle applicatif `casse_app`.
smoke:
	@$(compose) -f $(compose_file) --profile test up -d api-test
	@SMOKE_API_URL=$(SMOKE_API_URL) python scripts/smoke_app_role.py

test:
	$(compose) -f $(compose_file) exec api pytest -q

cov:
	$(compose) -f $(compose_file) exec api pytest -q --cov=app --cov-report=term-missing

# ===================
# Qualité
# ===================

lint:
	$(compose) -f $(compose_file) exec -T api ruff check app migrations scripts tests
	$(compose) -f $(compose_file) exec -T api ruff format --check app migrations scripts tests

fmt:
	$(compose) -f $(compose_file) exec api ruff check --fix app migrations scripts tests
	$(compose) -f $(compose_file) exec api ruff format app migrations scripts tests

check: lint check-migrations test

# ===================
# Nettoyage
# ===================

clean:
	rm -rf __pycache__ .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -exec rm -rf {} +

# ===================
# Environnement virtuel
# ===================

venv:
	@echo "Création de l'environnement virtuel $(VENV)..."
	python -m venv $(VENV)
	@echo "Environnement virtuel créé. Activate with:"
	@echo "  Windows (PowerShell) : .venv\\Scripts\\Activate.ps1"
	@echo "  Windows (cmd) : .venv\\Scripts\\activate.bat"
	@echo "  Linux/macOS : source .venv/bin/activate"

install: venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements-dev.txt
	@echo "Dépendances installées."

freeze:
	$(PIP) freeze > requirements.txt
	@echo "requirements.txt régénéré."

freeze-dev: freeze
	@echo "Adaptez requirements-dev.txt manuellement ou avec pip-tools."
