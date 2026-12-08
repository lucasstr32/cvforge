-- One-off database bootstrap. Run as the Entra admin: part one on the `postgres`
-- database, part two on `reports`. Replace <MIGRATOR_IDENTITY>, <API_IDENTITY> and
-- <WORKER_IDENTITY> with the names of the managed identities (the deployment prints them). Each
-- identity gets a database login role of the same name. The api's and the worker's rights go to a
-- plain role, reports_app, which the migrations also name (they revoke update and delete on the
-- audit log from it), so the name must not change.
-- The statements are safe to run again, except the create_principal calls: leave out the ones
-- that already ran (the worker's was added later).

-- Part one, on the `postgres` database:
SELECT * FROM pgaadauth_create_principal('<MIGRATOR_IDENTITY>', false, false);
SELECT * FROM pgaadauth_create_principal('<API_IDENTITY>', false, false);
SELECT * FROM pgaadauth_create_principal('<WORKER_IDENTITY>', false, false);

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'reports_app') THEN
    CREATE ROLE reports_app NOLOGIN;
  END IF;
END
$$;
GRANT reports_app TO "<API_IDENTITY>";
GRANT reports_app TO "<WORKER_IDENTITY>";

-- The migrator owns the schema, as locally. Changing an owner needs membership in the new owner.
GRANT "<MIGRATOR_IDENTITY>" TO CURRENT_USER;
ALTER DATABASE reports OWNER TO "<MIGRATOR_IDENTITY>";
REVOKE ALL ON DATABASE reports FROM PUBLIC;
REVOKE ALL ON DATABASE reports FROM "<API_IDENTITY>";
REVOKE ALL ON DATABASE reports FROM "<WORKER_IDENTITY>";
GRANT CONNECT ON DATABASE reports TO reports_app;

-- Part two, on the `reports` database:
-- On Azure the public schema is not the database owner's, so the migrator needs the right to
-- create tables in it (locally it gets this for free).
GRANT USAGE, CREATE ON SCHEMA public TO "<MIGRATOR_IDENTITY>";
REVOKE ALL ON SCHEMA public FROM "<API_IDENTITY>";
REVOKE ALL ON SCHEMA public FROM "<WORKER_IDENTITY>";
GRANT USAGE ON SCHEMA public TO reports_app;
ALTER DEFAULT PRIVILEGES FOR ROLE "<MIGRATOR_IDENTITY>" IN SCHEMA public
  REVOKE ALL ON TABLES FROM "<API_IDENTITY>";
ALTER DEFAULT PRIVILEGES FOR ROLE "<MIGRATOR_IDENTITY>" IN SCHEMA public
  REVOKE ALL ON SEQUENCES FROM "<API_IDENTITY>";
ALTER DEFAULT PRIVILEGES FOR ROLE "<MIGRATOR_IDENTITY>" IN SCHEMA public
  REVOKE ALL ON TABLES FROM "<WORKER_IDENTITY>";
ALTER DEFAULT PRIVILEGES FOR ROLE "<MIGRATOR_IDENTITY>" IN SCHEMA public
  REVOKE ALL ON SEQUENCES FROM "<WORKER_IDENTITY>";
ALTER DEFAULT PRIVILEGES FOR ROLE "<MIGRATOR_IDENTITY>" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO reports_app;
ALTER DEFAULT PRIVILEGES FOR ROLE "<MIGRATOR_IDENTITY>" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO reports_app;
