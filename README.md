# Caisse POS — Projet complet (caisse, stock, clients, fournisseurs, facturation, Sage 100/X3)

Monorepo **FastAPI (backend) + React/TypeScript (frontend)** pour une application de point de vente, gestion de stock, clients/fournisseurs, facturation et intégration comptable Sage 100/X3.

## Stack (fondée sur le brief)

- **Backend** : Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.x async + Alembic, PostgreSQL, JWT (access+refresh), argon2/bcrypt, python-barcode/Qrcode/Pillow, WeasyPrint/ReportLab, upload local abstrait, tests pytest+httpx.
- **Frontend** : React 18 + TS + Vite, Tailwind + shadcn/ui, lucide-react, React Router, TanStack Query, React Hook Form + Zod, Zustand, TanStack Table.
- **DevOps** : Docker + docker-compose (api, db, front), .env.example, Makefile/scripts, README détaillé.
- **File asynchrone** : **arq + Redis** dès la phase 0 (docker-compose), pour synchro Sage, rapports lourds, PDF/étiquettes en masse, courriels. BackgroundTasks FastAPI uniquement pour tâches triviales. Driver DB : asyncpg.

## Architecture organisationnelle (mode Sage X3 / multi-tout dès le départ)

Hiérarchie obligatoire : **Groupe (optionnel) → Société → Site → Dépôt → Caisse (registre)**

- **Société** : raison sociale, pays/légalisation, devise, exercice fiscal, plan de taxes, numérotation, paramètres Sage.
- **Site** : établissement / point de vente, rattaché à une société, avec adresse et contact.
- **Dépôt** : rattaché à un site, plusieurs par site possible ; le stock est géré par dépôt.
- **Caisse** : rattachée à un site, avec dépôt de vente par défaut.
- Toutes les entités métier portent `company_id` et, selon le cas, `site_id` / `warehouse_id`.
- Articles, clients et fournisseurs peuvent être partagés au niveau groupe/société avec des paramètres spécifiques par site (prix, stock).
- Utilisateurs : affectation à une ou plusieurs sociétés/sites, avec des rôles possibles par site.
- Filtrage automatique par société/site actifs côté backend (contexte dans le token + dépendance FastAPI), sélecteur de société/site dans la navbar.
- Numérotation des documents (factures, tickets, BC…) par société/site, séquentielle et sans trou.

## Configuration (aucune valeur en dur)

- Pays, devise, taxes **par société**.
- Légalisation / Pays : table de référence (pays, devise par défaut, format NIF/RCCM/identifiant fiscal, règles de numérotation).
- Devises : code ISO, symbole, décimales, séparateurs, taux de change datés.
- Codes taxe (TVA, TPS, TVQ…) : libellé, taux, compte comptable, date de validité.
- Régimes de taxe : règles d'application (assujetti, exonéré, export…) rattachées aux clients, fournisseurs et articles.
- Moyens de paiement configurables par société.
- Packs de seed facultatifs et modifiables (ex. XOF/FCFA + TVA 18 %, EUR + TVA FR, CAD + TPS/TVQ). Un pack = jeu de données, jamais du code.

## Cible POS

Application web responsive : écran tactile autonome (Chromium en kiosque) ET desktop classique.

- Impression : par défaut impression navigateur (HTML/CSS 58/80 mm) + PDF. Option ultérieure : ESC/POS via backend (phase 8).
- PWA/hors-ligne prévue en architecture (service worker, file d'attente locale des ventes), implémentation en phase 8.
- Lecteurs de codes-barres : mode clavier (HID) en priorité.

## Sage (phase 7)

- Dès la phase 0 : interface `AccountingConnector`, mapping configurable, champs `external_id`/statut de synchro, file de synchro.
- Phase 7 : export fichier (CSV/TXT) fonctionnel pour Sage 100 ET Sage X3, modèles de colonnes paramétrables, écritures à la clôture de caisse, journal de synchro, relance manuelle.
- Connecteurs API (Sage 100 passerelle, Sage X3 REST/SOAP) : squelettes propres et testables avec un mock, activés quand accès réels disponibles.

## Phases (récapitulatif)

| Phase | Contenu | État |
|-------|---------|------|
| 0 | Arborescence, Docker, config, modèle de données global + schéma ER, migrations Alembic, auth, utilisateurs, rôles et permissions | **faite** |
| 1 | Paramètres société, légalisation, devises, taxes, moyens de paiement, numérotation | **faite** |
| 2 | Catégories, articles (SKU, image, codes-barres, étiquettes, import/export) | **faite** |
| 3 | Stock (mouvements, inventaire, multi-dépôts, valorisation CMUP) et fournisseurs/achats (bons de commande, réceptions, factures, paiements, retours, balance âgée, relevés) | **faite** |
| 4 | Caisse (ouverture/fermeture, sessions, écarts, ventilation, rapport Z) | à venir |
| 5 | Ventes/POS/facturation (tickets, factures, proformas, devis, avoirs) | à venir |
| 6 | Sage 100/X3 (export fichier + connecteurs API mock) | à venir |
| 7 | Rapports/dashboard, PWA hors-ligne, impression ESC/POS | à venir |

Les phases 0 à 3 sont livrées et vérifiées (ruff, alembic, pytest, typecheck,
lint, build, Playwright). La suite du plan reste à faire.

## Ce qui a été livré (Phase 0)

- Monorepo `backend/` + `frontend/`, architecture en couches.
- Environnement virtuel Python (`backend/.venv`) avec dépendances installées, fichiers `requirements.txt` et `requirements-dev.txt` générés depuis `pyproject.toml`.
- Dockerfile modifié pour utiliser `pip install -r requirements.txt` (meilleur cache de couches).
- Doublon `Dockerfile.backend` supprimé (un seul `Dockerfile` cohérent).
- Make commands ajoutés : `make venv`, `make install`, `make freeze`.
- Script PowerShell `backend/scripts/setup.ps1` pour Windows sans make.
- `.gitignore` complet : `.venv/`, `__pycache__/`, `.env`, `*.pyc`, `uploads/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`.
- Fichier `.env` local supprimé (seul `.env.example` est versionné).
- Test minimal `tests/test_health.py` (GET /health → 200) pour valider l'environnement.
- Correction import SQLAlchemy : `server_default=now_utc()` → `server_default=func.now()` dans `common.py` et `cash.py`.
- Création de `app/models/category.py` et `app/models/stock.py` (manquants).
- Création de `app/models/user.py` (point d'entrée pour security.py).
- Correction `app/main.py` : `app.include_router(api_router.api_router, ...)`.
- Correction `app/core/security.py` : schemes=[settings.password_hash_algorithm] sans doublon bcrypt.
- Placeholder `authenticate_user` ajouté dans security.py (à implémenter en Phase 1).
- 테이블 `Category` dupliquée dans `product.py` supprimée (déjà dans `category.py`).

- Backend : FastAPI + SQLAlchemy async + Alembic + Pydantic v2, modèles de données complets (organisation, devises, taxes, moyens de paiement, numérotation, caisse, produits/catégories/stock, clients, fournisseurs, ventes, facturation, audit, Sage), schémas, services squelette, routeurs squelette, erreurs centralisées, logging structuré, ARQ + worker placeholder.
- Frontend : React 18 + TS + Vite, Tailwind, thème clair/sombre, client API, build fonctionnel.
- DevOps : docker-compose (api, db, redis), Dockerfile backend + frontend, Makefile, .env.example.
- Documentation : README général + README backend/frontend + ERD Mermaid + assumptions.

Voir `backend/README.backend.md`, `frontend/README.frontend.md`, `docs/ERD.md`, `docs/ASSUMPTIONS.md`.

## Hypothèses raisonnables retenues (à valider)

Voir le fichier `docs/ASSUMPTIONS.md`.

## Installation sur une machine vierge

Prérequis : Docker + Docker Compose, et Python 3.12 (pour les scripts locaux).

1. **Copier la configuration** : `cp Backend/.env.example Backend/.env`, puis adapter
   `SECRET_KEY`, les mots de passe PostgreSQL et `DATABASE_URL`.
2. **Démarrer les conteneurs** : `cd Backend && docker compose up -d db redis`.
3. **Créer le rôle applicatif** `casse_app` (hors migration, une seule fois par cluster) :
   `docker compose exec -T db psql -U casse_user -d casse_pos \
   -v app_password='casse_app_pass' < scripts/create_app_role.sql`
   (équivalent : `make app-role APP_DB_PASSWORD=...`).
4. **Appliquer les migrations** : `docker compose up -d api`, puis
   `docker compose exec api alembic upgrade head` (ou `make migrate`).
5. **Charger le seed de départ** (permissions, rôles système, société, site, dépôt, admin) :
   `docker compose exec api python -m scripts.seed` (ou `make seed`).
6. **Vérifier** : `curl http://127.0.0.1:8000/health` et se connecter avec le compte
   administrateur affiché par le seed.

Pour les tests : la base `casse_pos_test` est créée automatiquement par `pytest`
(migration Alembic incluse). L'API de test s'obtient avec
`docker compose --profile test up -d api-test` (port 8090).

## Commandes de lancement (développement)

Depuis `Backend/` :

- API : `docker compose up -d` puis `docker compose exec api alembic upgrade head`
  et `docker compose exec api python -m scripts.seed`.
- Tests et contrôles : `ruff check app migrations scripts tests`,
  `ruff format --check app migrations scripts tests`, `alembic check`,
  `pytest -q`.
- API de test pour Playwright : `docker compose --profile test up -d api-test`
  (port 8090).

Depuis `Frontend/` :

- Développement : `npm run dev` (http://localhost:3000, API sur 8000).
- Contrôles : `npm test` (tests unitaires, dont la neutralisation CSV),
  `npm run typecheck`, `npm run lint`, `npm run build`.
- Tests navigateur : `npx playwright test` (front sur 3000, API de test sur 8090).
