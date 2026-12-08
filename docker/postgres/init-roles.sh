#!/bin/bash
# Creates the two application roles and the two databases (dev and test) on first start.
#
# reports_migrator owns the schema and runs Alembic. reports_app is the runtime role: it can
# read and write rows but cannot change the schema. Neither is a superuser.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username postgres --dbname postgres \
  -v app_pw="$DB_PASSWORD" -v mig_pw="$DB_MIGRATIONS_PASSWORD" <<'SQL'
CREATE ROLE reports_migrator LOGIN PASSWORD :'mig_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE reports_app LOGIN PASSWORD :'app_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

CREATE DATABASE reports OWNER reports_migrator;
CREATE DATABASE reports_test OWNER reports_migrator;
REVOKE ALL ON DATABASE reports FROM PUBLIC;
REVOKE ALL ON DATABASE reports_test FROM PUBLIC;
GRANT CONNECT ON DATABASE reports TO reports_app;
GRANT CONNECT ON DATABASE reports_test TO reports_app;
SQL

# Rows and sequences created later by the migrator are usable by the app role automatically.
for db in reports reports_test; do
  psql -v ON_ERROR_STOP=1 --username postgres --dbname "$db" <<'SQL'
GRANT USAGE ON SCHEMA public TO reports_app;
ALTER DEFAULT PRIVILEGES FOR ROLE reports_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO reports_app;
ALTER DEFAULT PRIVILEGES FOR ROLE reports_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO reports_app;
SQL
done
