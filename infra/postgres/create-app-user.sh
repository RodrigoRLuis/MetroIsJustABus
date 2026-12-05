#!/bin/sh
# Creates the component's application role on the first start of an empty database volume.
# The role gets no privileges here: the component's migrations grant data rights only (ADR-004).
set -eu

: "${APP_DB_USER:?APP_DB_USER must name the application role}"
: "${APP_DB_PASSWORD:?APP_DB_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v app_user="$APP_DB_USER" -v app_password="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password';
SQL
