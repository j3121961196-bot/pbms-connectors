-- Shows a registry database, read-only, in the PBMS (Odoo) registry menus.
-- Only for registers that use the "db" connector.
--
-- Run once on the PBMS database, as a PostgreSQL superuser (psql 15 or later):
--
--   read -rs REGISTRY_PASSWORD && export REGISTRY_PASSWORD
--   psql -d <pbms_db> -v pbms_user=<odoo_db_user> -v registry_host=<host> \
--        -v registry_db=<db> -v registry_user=<read_only_user> \
--        -f link_registry_db.sql
--
-- Optional: -v registry_port=5432 -v registry_schema=public -v sslmode=require
--
-- To undo: DROP SCHEMA registry_link CASCADE; DROP SERVER pbms_registry CASCADE;

\set ON_ERROR_STOP on
\getenv registry_password REGISTRY_PASSWORD
\if :{?registry_port}
\else
  \set registry_port 5432
\endif
\if :{?registry_schema}
\else
  \set registry_schema public
\endif
\if :{?sslmode}
\else
  \set sslmode prefer
\endif

BEGIN;

CREATE EXTENSION IF NOT EXISTS postgres_fdw;
CREATE SERVER pbms_registry FOREIGN DATA WRAPPER postgres_fdw OPTIONS (
    host :'registry_host', port :'registry_port', dbname :'registry_db',
    sslmode :'sslmode', updatable 'false', use_remote_estimate 'true'
);
CREATE USER MAPPING FOR :"pbms_user" SERVER pbms_registry
    OPTIONS (user :'registry_user', password :'registry_password');
GRANT USAGE ON FOREIGN SERVER pbms_registry TO :"pbms_user";
CREATE SCHEMA registry_link AUTHORIZATION :"pbms_user";

SET LOCAL ROLE :"pbms_user";

IMPORT FOREIGN SCHEMA :"registry_schema" LIMIT TO (
    g2p_register_farmers,
    g2p_register_households,
    g2p_register_persons_with_disability
) FROM SERVER pbms_registry INTO registry_link;

-- Odoo needs integer ids; registry records are keyed by internal_record_id.
CREATE TABLE registry_link.record_ids (
    id serial PRIMARY KEY,
    register text NOT NULL,
    internal_record_id text NOT NULL,
    UNIQUE (register, internal_record_id)
);

-- Gives new registry records an id. The addon's scheduled action calls this.
CREATE FUNCTION registry_link.refresh() RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    name text;
BEGIN
    FOR name IN
        SELECT foreign_table_name FROM information_schema.foreign_tables
        WHERE foreign_table_schema = 'registry_link'
    LOOP
        -- NOT EXISTS keeps known records from consuming sequence values.
        EXECUTE format(
            'INSERT INTO registry_link.record_ids (register, internal_record_id)
             SELECT %L, r.internal_record_id FROM registry_link.%I r
             WHERE r.internal_record_id IS NOT NULL AND NOT EXISTS (
                 SELECT 1 FROM registry_link.record_ids i
                 WHERE i.register = %L
                   AND i.internal_record_id = r.internal_record_id::text)
             ON CONFLICT DO NOTHING',
            name, name, name);
    END LOOP;
END $$;

DO $$
DECLARE
    name text;
    linked int := 0;
BEGIN
    FOR name IN
        SELECT foreign_table_name FROM information_schema.foreign_tables
        WHERE foreign_table_schema = 'registry_link'
    LOOP
        EXECUTE format(
            'CREATE VIEW public.%I AS
             SELECT i.id, r.* FROM registry_link.%I r
             JOIN registry_link.record_ids i
               ON i.register = %L
              AND i.internal_record_id = r.internal_record_id::text',
            name, name, name);
        linked := linked + 1;
        RAISE NOTICE 'linked %', name;
    END LOOP;
    IF linked = 0 THEN
        RAISE EXCEPTION 'no registry tables found in that database and schema';
    END IF;
END $$;

SELECT registry_link.refresh();

COMMIT;
