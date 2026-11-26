#!/bin/sh
set -eu

: "${AI_NOTES_DB_NAME:?AI_NOTES_DB_NAME is required}"
psql \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  --set=ON_ERROR_STOP=1 \
  --set=app_database="$AI_NOTES_DB_NAME" \
  --set=database_owner="$POSTGRES_USER" <<'SQL'
SELECT format(
    'CREATE DATABASE %I OWNER %I',
    :'app_database',
    :'database_owner'
)
WHERE NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_database WHERE datname = :'app_database'
)
\gexec
SQL

psql \
  --username "$POSTGRES_USER" \
  --dbname "$AI_NOTES_DB_NAME" \
  --set=ON_ERROR_STOP=1 \
  --file=/opt/ai-notes/database/schema.sql

psql \
  --username "$POSTGRES_USER" \
  --dbname "$AI_NOTES_DB_NAME" \
  --set=ON_ERROR_STOP=1 \
  --file=/opt/ai-notes/database/seed.sql
