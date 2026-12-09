#!/bin/sh
set -eu
export NEXTMOVE_APP_PASSWORD="$(cat /run/secrets/app_db_password)"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_password NEXTMOVE_APP_PASSWORD
CREATE ROLE nextmove LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
ALTER DATABASE nextmove OWNER TO nextmove;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
SQL
