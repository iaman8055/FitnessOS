#!/usr/bin/env bash
# Creates the FitnessOS database roles (docs/DATABASE_DESIGN.md §2).
#   fitnessos_owner     owns the database/schema; runs migrations (NOT superuser)
#   fitnessos_app       runtime role; NO BYPASSRLS → tenant RLS always applies
#   fitnessos_platform  platform-scope role; BYPASSRLS; used only by platform code paths
#
# Runs automatically on first start of the postgres container (docker-entrypoint-initdb.d),
# and can be run manually in CI with PGHOST/PGUSER/PGPASSWORD set.
set -euo pipefail

: "${FOS_DB_NAME:?}" "${FOS_DB_OWNER_PASSWORD:?}" "${FOS_DB_APP_PASSWORD:?}" "${FOS_DB_PLATFORM_PASSWORD:?}"

psql -v ON_ERROR_STOP=1 \
  --username "${POSTGRES_USER:-postgres}" --dbname "${POSTGRES_DB:-postgres}" \
  -v db="$FOS_DB_NAME" \
  -v owner_pw="$FOS_DB_OWNER_PASSWORD" \
  -v app_pw="$FOS_DB_APP_PASSWORD" \
  -v platform_pw="$FOS_DB_PLATFORM_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE fitnessos_owner LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'fitnessos_owner') \gexec
SELECT 'CREATE ROLE fitnessos_app LOGIN NOSUPERUSER NOBYPASSRLS'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'fitnessos_app') \gexec
SELECT 'CREATE ROLE fitnessos_platform LOGIN NOSUPERUSER BYPASSRLS'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'fitnessos_platform') \gexec

ALTER ROLE fitnessos_owner    PASSWORD :'owner_pw';
ALTER ROLE fitnessos_app      PASSWORD :'app_pw';
ALTER ROLE fitnessos_platform PASSWORD :'platform_pw';

SELECT format('CREATE DATABASE %I OWNER fitnessos_owner', :'db')
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'db') \gexec

SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'db') \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO fitnessos_app, fitnessos_platform', :'db') \gexec
SQL

echo "FitnessOS roles ready for database ${FOS_DB_NAME}"
