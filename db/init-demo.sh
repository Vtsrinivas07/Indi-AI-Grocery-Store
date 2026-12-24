#!/bin/sh
set -eu

# Runs during PostgreSQL container initialization (/docker-entrypoint-initdb.d)
# Creates schema, demo seed, n8n workflow tables, least-privilege role, and
# moves Balaji Kirana (STORE003) to DEMO_LAT / DEMO_LNG + SHOPKEEPER_PHONE.

DB_NAME="${POSTGRES_DB:-indi_kirana}"
DB_USER="${POSTGRES_USER:-indi_owner}"
APP_PASSWORD="${DB_APP_PASSWORD:-kirana_dev_pass}"

psql -v ON_ERROR_STOP=1 --username "$DB_USER" --dbname "$DB_NAME" -f /opt/indi-db/schema.sql
psql -v ON_ERROR_STOP=1 --username "$DB_USER" --dbname "$DB_NAME" -f /opt/indi-db/seed.sql
psql -v ON_ERROR_STOP=1 --username "$DB_USER" --dbname "$DB_NAME" -f /opt/indi-db/n8n-setup.sql
psql -v ON_ERROR_STOP=1 --username "$DB_USER" --dbname "$DB_NAME" -f /opt/indi-db/retention-policy.sql
psql -v ON_ERROR_STOP=1 --username "$DB_USER" --dbname "$DB_NAME" -v app_password="$APP_PASSWORD" -f /opt/indi-db/least-privilege.sql

# Point STORE003 (Balaji Kirana) to user's test location (~0.42 km offset) and phone
if [ -n "${SHOPKEEPER_PHONE:-}" ] || [ -n "${DEMO_LAT:-}" ] || [ -n "${DEMO_LNG:-}" ]; then
  CLEAN_PHONE=$(printf '%s' "${SHOPKEEPER_PHONE:-919876543210}" | tr -cd '0-9')
  LAT="${DEMO_LAT:-17.4485}"
  LNG="${DEMO_LNG:-78.3915}"
  psql -v ON_ERROR_STOP=1 --username "$DB_USER" --dbname "$DB_NAME" \
    -v phone="$CLEAN_PHONE" -v lat="$LAT" -v lng="$LNG" <<'SQL'
UPDATE stores
SET owner_phone = CASE WHEN :'phone' <> '' THEN :'phone' ELSE owner_phone END,
    lat = (:'lat')::double precision + 0.00378,
    lng = (:'lng')::double precision
WHERE id = 'STORE003';

UPDATE stores SET lat = (:'lat')::double precision + 0.00270, lng = (:'lng')::double precision WHERE id = 'STORE001';
UPDATE stores SET lat = (:'lat')::double precision - 0.00620, lng = (:'lng')::double precision WHERE id = 'STORE002';
UPDATE stores SET lat = (:'lat')::double precision + 0.01664, lng = (:'lng')::double precision WHERE id = 'STORE004';
SQL
fi

echo "Indi AI Kirana PostgreSQL initialization complete."
