-- Rôle PostgreSQL dédié aux tests : accès à `casse_pos_test` UNIQUEMENT.
--
-- À appliquer en superutilisateur, connecté à la base de test :
--   docker compose exec -T db psql -U casse_user -d casse_pos_test < scripts/create_test_role.sql
--
-- Mot de passe de test uniquement : ce rôle ne sert qu'aux tests automatisés
-- (pytest et API E2E sur le port 8090), jamais à l'application de dev.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'caisse_test') THEN
        CREATE ROLE caisse_test LOGIN PASSWORD 'caisse_test_pwd';
    END IF;
END
$$;

-- Aucun droit sur la base de développement : CONNECT est retiré à PUBLIC sur
-- `casse_pos` (sinon tout rôle en hérite) puis rendu au seul rôle applicatif.
REVOKE CONNECT ON DATABASE casse_pos FROM PUBLIC;
GRANT CONNECT ON DATABASE casse_pos TO casse_user;
REVOKE ALL ON DATABASE casse_pos FROM caisse_test;

-- Droits complets sur la base de test seulement.
GRANT CONNECT, CREATE, TEMPORARY ON DATABASE casse_pos_test TO caisse_test;
ALTER DATABASE casse_pos_test OWNER TO caisse_test;
GRANT ALL ON SCHEMA public TO caisse_test;

-- Les tables déjà migrées appartiennent à `casse_user` : on les transfère au
-- rôle de test pour qu'il puisse migrer, vider et réécrire la base de test.
DO $$
DECLARE
    item record;
BEGIN
    FOR item IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
        EXECUTE format('ALTER TABLE public.%I OWNER TO caisse_test', item.tablename);
    END LOOP;
    FOR item IN SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' LOOP
        EXECUTE format('ALTER SEQUENCE public.%I OWNER TO caisse_test', item.sequencename);
    END LOOP;
END
$$;
