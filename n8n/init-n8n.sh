#!/bin/sh
set -eu

# ==============================================================================
# n8n-init: Zero-touch credential & workflow provisioning (Guide Section 12)
# Creates 6 credentials from environment secrets, imports the 89-node main
# workflow, meta GET verify workflow, and error-alert workflow, then exits.
# ==============================================================================

CREDS_FILE="/tmp/indi_creds_$$.json"
trap 'rm -f "$CREDS_FILE"' EXIT

DB_HOST="${POSTGRES_HOST:-postgres}"
DB_PORT="${POSTGRES_PORT:-5432}"
DB_NAME="${POSTGRES_DB:-indi_kirana}"
DB_USER="${DB_APP_USER:-kirana_app}"
DB_PASS="${DB_APP_PASSWORD:-kirana_dev_pass}"

WA_TOKEN="${WHATSAPP_TOKEN:-}"
WA_BIZ_ID="${WHATSAPP_BUSINESS_ACCOUNT_ID:-}"
BACKEND_KEY="${BACKEND_API_KEY:-}"
LG_KEY="${LANGGRAPH_WEBHOOK_KEY:-}"
GEMINI_KEY="${GEMINI_API_KEY:-}"

cat > "$CREDS_FILE" <<EOF
[
  {
    "id": "cred_postgres",
    "name": "Kirana Postgres (kirana_app)",
    "type": "postgres",
    "data": {
      "host": "$DB_HOST",
      "database": "$DB_NAME",
      "user": "$DB_USER",
      "password": "$DB_PASS",
      "port": $DB_PORT,
      "ssl": "disable"
    }
  },
  {
    "id": "cred_whatsapp_bearer",
    "name": "WhatsApp Cloud Auth",
    "type": "httpHeaderAuth",
    "data": {
      "name": "Authorization",
      "value": "Bearer $WA_TOKEN"
    }
  },
  {
    "id": "cred_backend_api_key",
    "name": "Backend API Key (Node + FastAPI)",
    "type": "httpHeaderAuth",
    "data": {
      "name": "x-api-key",
      "value": "$BACKEND_KEY"
    }
  },
  {
    "id": "cred_langgraph_key",
    "name": "LangGraph Webhook Secret",
    "type": "httpHeaderAuth",
    "data": {
      "name": "x-api-key",
      "value": "$LG_KEY"
    }
  },
  {
    "id": "cred_gemini_api",
    "name": "Google Gemini API",
    "type": "googlePalmApi",
    "data": {
      "apiKey": "$GEMINI_KEY",
      "host": "https://generativelanguage.googleapis.com"
    }
  },
  {
    "id": "cred_whatsapp_app",
    "name": "WhatsApp Business Cloud Account",
    "type": "whatsAppApi",
    "data": {
      "accessToken": "$WA_TOKEN",
      "businessAccountId": "$WA_BIZ_ID"
    }
  }
]
EOF

echo "Importing 6 credentials into n8n..."
n8n import:credentials --input="$CREDS_FILE"
rm -f "$CREDS_FILE"

echo "Importing error, meta-verify, and 89-node Indi AI Kirana workflows..."
n8n import:workflow --input=/opt/indi-n8n/error-workflow.json
n8n import:workflow --input=/opt/indi-n8n/meta-verify-workflow.json
n8n import:workflow --input=/opt/indi-n8n/workflow.json

echo "Publishing workflows..."
for wf_id in indi-kirana-error-alert indi-kirana-meta-verify indi-kirana-zero-cost; do
  if n8n publish:workflow --id="$wf_id" >/dev/null 2>&1; then
    echo "Published $wf_id via publish:workflow"
  elif n8n update:workflow --id="$wf_id" --active=true >/dev/null 2>&1; then
    echo "Activated $wf_id via update:workflow"
  else
    echo "Note: Could not auto-publish $wf_id via CLI; publish once in n8n UI after owner setup."
  fi
done

echo "n8n-init completed cleanly."
