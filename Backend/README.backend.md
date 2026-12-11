# Backend — Guide rapide

## Prérequis

- Docker + docker-compose
- (optionnel) Python 3.12+ pour exécuter localement sans conteneur

## Environnement virtuel Python

Un environnement virtuel `.venv` est utilisé pour isoler les dépendances.

### Création et activation

```bash
cd backend
make venv     # crée .venv
make install  # installe requirements-dev.txt
```

### Activation manuelle

- **Windows (PowerShell)** : `.venv\Scripts\Activate.ps1`
- **Windows (cmd)** : `.venv\Scripts\activate.bat`
- **Linux/macOS** : `source .venv/bin/activate`

### Sans make (PowerShell Windows)

```powershell
.\scripts\setup.ps1
```

### Régénérer les fichiers requirements

```bash
make freeze   # régénère requirements.txt depuis le venv
```

> Les fichiers `requirements.txt` et `requirements-dev.txt` sont générés depuis `pyproject.toml`.
> `pyproject.toml` reste la source de vérité ; les requirements sont une exportation pour Docker et la reproductibilité.

## Rôles PostgreSQL et deux URLs

L'application ne se connecte plus avec le rôle propriétaire. Deux URLs distinctes :

- `MIGRATION_DATABASE_URL` : rôle propriétaire (`casse_user` en dev). Alembic, seed et scripts.
- `DATABASE_URL` : rôle applicatif `casse_app`. API et worker arq. Ce rôle n'est propriétaire d'aucune table et le journal `stock_movements` est en `SELECT`/`INSERT` seulement.

Le rôle `casse_app` est créé hors migration, car son mot de passe ne doit pas être versionné :

```bash
# 1. Choisir un mot de passe (exportez-le, ne le commitez pas).
export APP_DB_PASSWORD='un-mot-de-passe-fort'

# 2. Créer le rôle (idempotent) :
make app-role
```

> `scripts/create_app_role.sql` ne fait que créer le rôle et poser son mot de passe. Les `GRANT`/`REVOKE` et les `ALTER DEFAULT PRIVILEGES` restent dans les migrations Alembic.
> Toute nouvelle table ou séquence créée par migration est donc utilisable par `casse_app` sans migration supplémentaire.

Avant toute migration, sauvegardez la base de dev :

```bash
make backup-dev   # backups/dev-<horodatage>.dump
make migrate      # alembic upgrade head (MIGRATION_DATABASE_URL)
```

## Démarrage (docker-compose)

```bash
cd backend
make app-role   # une seule fois (ou après un changement de mot de passe)
make up
# ou docker compose -f docker-compose.yml up --build -d
```

L'API est disponible sur `http://localhost:8080` (port publié par `API_PORT`, défaut 8080 pour correspondre au front ; le conteneur écoute toujours sur 8000 en interne) et les docs sur `/docs`.

> Si 8080 est déjà utilisé sur la machine hôte, changez `API_PORT` dans `.env` (ex. 8081) et mettez à jour `VITE_API_URL` côté front. Évitez 8000 si un autre projet y est déjà alloué.

## Réinitialiser un mot de passe (admin, hors API)

Quand un compte est verrouillé ou que le mot de passe est perdu, le script
`scripts/reset_password.py` réinitialise le mot de passe, remet les tentatives à zéro
et lève le verrouillage (comme la route `POST /auth/reset-password`, mais sans jeton).

```bash
# dans le conteneur api (code monté)
docker compose exec -T api env RESET_EMAIL=admin@caisse.local RESET_NEW_PASSWORD='NouveauMdp!2026' python scripts/reset_password.py

# ou via make
make reset-password EMAIL=admin@caisse.local NEW_PASSWORD='NouveauMdp!2026'
```

Il affiche la base cible et l'état après mise à jour (is_active, is_superuser,
is_locked, failed_login_attempts). `RESET_DB_URL` permet de cibler une autre base.
Le script ne crée pas d'utilisateur : il échoue en listant les comptes existants si
l'e-mail est inconnu.

## Scripts de base de test (jamais la dev)

`scripts/rebuild_test_db.py` et `scripts/check_migrations.py` recréent une base de
**test** à partir de la chaîne de migrations. Ils portent un **garde-fou** : ils
refusent de tourner si la base cible ne se termine pas par `_test` (exit 1), pour ne
jamais détruire la base de développement (`casse_pos`). Les outils de test (pytest,
`tests/test_stock_concurrency.py`) utilisent la base `<base>_test` (voir
`tests/conftest.py`), qui lève aussi si ce n'est pas le cas.

```bash
make rebuild-test-db          # reconstruit casse_pos_test depuis les migrations
make check-migrations-db      # rejoue la chaîne sur casse_pos_test et vérifie head+trigger
```

## Démarrage local (sans Docker)

Pour exécuter l'API directement sans conteneur (utile pour le développement) :

1. Créer et activer l'environnement virtuel (voir ci-dessus).
2. Copier `.env.example` en `.env` et ajuster les variables : `MIGRATION_DATABASE_URL` (rôle propriétaire), `DATABASE_URL` (rôle `casse_app`) et `APP_DB_PASSWORD`.
3. Appliquer les migrations : `alembic upgrade head`.
4. Démarrer le serveur avec rechargement sur le code `app/` :
   - `make run`  → `uvicorn app.main:app --reload --reload-dir app --host 127.0.0.1 --port 8000`
   - ou directement : `uvicorn app.main:app --reload --reload-dir app --host 127.0.0.1 --port 8000`

L'API est alors disponible sur `http://localhost:8000`.

> Pour un lancement **sur l'hôte (localhost)**, `DATABASE_URL` doit pointer sur la PG
> vue depuis l'hôte (`...@localhost:5432/casse_pos`), et `REDIS_URL` sur
> `redis://localhost:6379/0` — pas sur les noms de service `db`/`redis`, qui ne
> résolvent que dans le réseau docker interne. `--reload-dir app` limite le
> rechargement au code applicatif.

## Migrations

```bash
make migrate        # alembic upgrade head
make migrate-down   # alembic downgrade -1
make migrate-current
```

## Seed (facultatif)

```bash
make seed
```

Le script de seed (`scripts/seed.py`) est à créer selon les packs choisis (ex. XOF/FCFA + TVA 18).

## Tests

```bash
make test   # pytest -q (base <base>_test, jamais la dev)
make cov    # pytest --cov=app
```

La concurrence stock (`tests/test_stock_concurrency.py`) est elle-même protégée :
elle échoue si la base cible ne se termine pas par `_test`.

## Qualité

```bash
make lint   # ruff check
make fmt    # ruff format
make check  # lint + test
```

## Variables d'environnement

Voir `.env.example`. Copiez-le en `.env` et ajustez selon votre hôte.

## Architecture

- `app/main.py` : application FastAPI, lifespan, CORS, error handlers.
- `app/core/config.py` : Pydantic settings.
- `app/core/database.py` : async engine + session factory.
- `app/core/security.py` : JWT, hachage, dépendances.
- `app/core/logging.py` : structlog JSON ou texte.
- `app/errors.py` : handlers d'exception.
- `app/models/` : SQLAlchemy (common, organization, users, auth, currencies, taxes, payments, numbering, cash, product, category, stock, customer, supplier, sale, invoice, audit, sage).
- `app/schemas/` : Pydantic contracts (common, organization, auth, pagination, sale, sage).
- `app/services/` : logique métier (organisation, auth).
- `app/repositories/` : helpers génériques de requête.
- `app/api/v1/routes/` : routeurs (auth, organization, cash, product, stock, customer, supplier, sale, invoice, sage).
- `app/workers/` : tâches ARQ (placeholder pour Sage, PDF, courriel).
- `migrations/` : Alembic async.
