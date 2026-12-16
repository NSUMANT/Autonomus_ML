#!/bin/sh
set -eu
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set=mlflow_user="$POSTGRES_USER" <<'SQL'
SELECT format('CREATE DATABASE %I OWNER %I', 'mlflow_tracking', :'mlflow_user')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'mlflow_tracking')\gexec
SQL
