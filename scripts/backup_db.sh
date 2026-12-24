#!/bin/sh
set -eu

# Create a compressed PostgreSQL backup of the indi_kirana database.
# Usage: ./scripts/backup_db.sh

BACKUP_DIR="${BACKUP_DIR:-./backups}"
mkdir -p "$BACKUP_DIR"
STAMP=$(date +%Y%m%d_%H%M%S)
OUT_FILE="$BACKUP_DIR/indi_kirana_${STAMP}.dump"

docker compose --env-file .env.demo -f docker-compose.demo.yml exec -T postgres \
  pg_dump -U "${POSTGRES_USER:-indi_owner}" -d "${POSTGRES_DB:-indi_kirana}" -Fc > "$OUT_FILE"

echo "Backup written to $OUT_FILE"
