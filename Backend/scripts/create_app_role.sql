-- Rôle PostgreSQL applicatif `casse_app` : propriétaire = migrations, droits DDL = aucun.
--
-- Créé hors migration, car un mot de passe ne doit jamais être écrit en dur dans
-- le code versionné. Le mot de passe vient d'une variable psql :
--
--   APP_DB_PASSWORD='...' \
--     psql -v app_password="$APP_DB_PASSWORD" -d casse_pos -f scripts/create_app_role.sql
--
-- Les GRANT/REVOKE et les ALTER DEFAULT PRIVILEGES restent dans les migrations
-- Alembic : ce script ne crée que le rôle et pose son mot de passe.

\set ON_ERROR_STOP on

-- Création idempotente sans mot de passe en clair dans ce fichier.
SELECT format(
    'CREATE ROLE casse_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD %L',
    :'app_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'casse_app')
\gexec

-- Le rôle doit pouvoir se connecter : attributs et mot de passe à jour.
ALTER ROLE casse_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD :'app_password';
