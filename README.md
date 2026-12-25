# Indi AI Kirana (Free Zero-Cost Edition)

WhatsApp-first hyperlocal grocery ordering for neighbourhood **kirana** stores — built with **n8n (89-node / 9-lane workflow)**, **Node.js + TypeScript + MCP Server**, **FastAPI + LangGraph + 768-dim Gemini RAG**, **PostgreSQL 16**, **OpenStreetMap Nominatim**, and **Meta WhatsApp Cloud API**.

> Designed for **zero recurring cloud cost** on a single laptop via Docker Compose + ngrok free plan + Google Gemini free tier + Meta WhatsApp Sandbox test number.

---

## Architecture (6 Containers)

| Container | Technology | Port | Purpose |
| --- | --- | --- | --- |
| `postgres` | `postgres:16-alpine` | `127.0.0.1:5432` | Stores 12 backend tables, 2 views, 1 trigger, 2 n8n tables, and least-privilege `kirana_app` user |
| `app` | Node.js 22 + TypeScript + Express | `127.0.0.1:3000` | Hosts `/mcp` (5 MCP tools), REST API, standalone fallback webhook, and `/simulator` UI |
| `ai-service` | Python 3.11 + FastAPI + LangGraph | `127.0.0.1:8000` | `gemini-embedding-001` (768-dim) local cosine RAG (`/rag/index`, `/rag/search`) + `/langgraph/run` |
| `n8n-init` | `n8nio/n8n:2.22.6` | — | One-shot init: creates 6 credentials from `.env.demo`, imports all 3 workflows, exits |
| `n8n` | `n8nio/n8n:2.22.6` | `127.0.0.1:5678` | Runs the 89-node, 9-lane WhatsApp order & AI agent workflow + error workflow |
| `ngrok` | `ngrok/ngrok:latest` | Public HTTPS | Exposes **only** `n8n:5678` to Meta WhatsApp Cloud API |

---

## 9-Lane n8n Workflow (`n8n/workflow.json` — 89 Working Nodes, 92 Connections)

1. **Lane 1 — Receive WhatsApp messages (11 nodes):** Meta `X-Hub-Signature-256` verification, message deduplication (`n8n_processed_messages`), 15 messages / 10 min spam rate limit, customer upsert + 30-min session load (`n8n_sessions`), and multilingual 8-way routing (`order`, `location`, `confirm`, `cancel`, `pin_only`, `nothing_pending`, `cart`, `menu`).
2. **Lane 2 — Read the order (11 nodes):** Looks up WhatsApp catalogue carts (`product_retailer_id`) directly in `products`; downloads WhatsApp voice notes, photos, and PDFs; fetches RAG combo hints; calls Google Gemini (`gemini-3.5-flash-lite`) with prompt-injection guards; detects English, Hindi, Telugu, Hinglish, and Tenglish.
3. **Lane 3 — No items found (7 nodes):** Read-only AI Agent (`Gemini Chat Model` + 5-turn `Chat Memory` + read-only `MCP Search Tools`) answers product/policy questions (never places orders) or asks for a grocery list.
4. **Lane 4 — Delivery location (9 nodes):** Uses WhatsApp GPS pin, saved customer coordinates, or OpenStreetMap Nominatim geocoding; rejects city-only matches (`AWAITING_ADDRESS`); sends an interactive one-tap `Send location` button with automatic plain-text fallback.
5. **Lane 5 — Stores, basket & summary (13 nodes):** Calls MCP `search_nearby_stores` (1 km radius) and `search_products`, prefers a single full-match shop (e.g. `Balaji Kirana`) else splits across stores, enforces INR 100 minimum per shop, and saves `AWAITING_CONFIRMATION` draft.
6. **Lane 6 — Customer replied YES (18 nodes):** Atomically claims draft (`DELETE ... RETURNING *`), re-checks live DB price & stock (prompts again if price changed, stops if sold out), checks `request_deduplication`, calls transactional MCP `create_orders`, and restores draft on transient failure.
7. **Lane 7 — Notify every store & record order (10 nodes):** Calls MCP `update_delivery` (`Awaiting Dispatch`), alerts every shopkeeper on WhatsApp with COD total + Google Maps pin link, confirms to customer, sets `Confirmed`, writes append-only `order_audit_logs`, refreshes `/rag/index`, and runs MCP `store_reports`.
8. **Lane 8 — Cancel & other replies (7 nodes):** Handles `NO`/`cancel` (`nahi`, `vaddu`, `kaadu`), standalone location pin (`pin_only`), `YES`/`NO` when nothing is waiting, and `MENU` (interactive WhatsApp catalogue with plain-text fallback).
9. **Lane 9 — LangGraph webhook (3 nodes):** Protected `/webhook/langgraph` endpoint (`x-api-key` required, `auto_confirm=false` by default).

Companion workflows in `n8n/`:
- `n8n/meta-verify-workflow.json` — responds to Meta's `GET /webhook/whatsapp` challenge verification.
- `n8n/error-workflow.json` — logs failed runs into `order_audit_logs` and optionally alerts `ALERT_RECIPIENT_PHONE`.

---

## Quick Start (8 Steps)

1. Create free accounts on **Meta for Developers** (WhatsApp test number), **ngrok** (free dev domain), and **Google AI Studio** (API key — do **not** attach billing).
2. Copy `.env.demo.example` to `.env.demo` and fill in your passwords, keys, `SHOPKEEPER_PHONE`, `DEMO_LAT`, and `DEMO_LNG`.
3. Add your phone and the shopkeeper's phone as verified recipients in Meta WhatsApp API Setup.
4. Start the local stack (excluding ngrok first):
   ```bash
   docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build n8n app ai-service
   ```
5. Open `http://localhost:5678` and create the n8n owner account.
6. Start ngrok and ensure all workflows are published in n8n:
   ```bash
   docker compose --env-file .env.demo -f docker-compose.demo.yml up -d ngrok
   ```
7. Point Meta WhatsApp Webhook URL to `https://<NGROK_DOMAIN>/webhook/whatsapp` using `WHATSAPP_VERIFY_TOKEN` and publish your Meta app (with a privacy-policy URL).
8. From the shopkeeper phone, send `"hi"` to your test number (opens the 24-hour Meta session window). From the customer phone, send a location pin, then `1 Tata salt, 1 milk, 1 white bread`, then `YES`.

---

## 5 MCP Tools (`POST /mcp` on port `3000`)

1. `search_nearby_stores` — Haversine lookup of active kirana shops within `1.0 km`.
2. `search_products` — Matches items & multilingual aliases against live stock; treats empty `items` list as no list.
3. `create_orders` — Atomic PostgreSQL transaction (`master_orders`, `store_sub_orders`, `order_items`, `delivery_queue`, stock decrement, `request_deduplication`, `order_audit_logs`).
4. `update_delivery` — Updates `delivery_queue` (`Awaiting Dispatch`, `Dispatched`, `Delivered`), rider, and ETA.
5. `store_reports` — Per-store order counts, COD cash expected, delivered value, pending dispatches, and low-stock items.

Also visit `http://localhost:3000/simulator` for an interactive local testing UI.

---

## Local Tests & Verification

```bash
# Node.js + TypeScript + MCP server tests
npm install
npm test

# Python FastAPI + LangGraph + 768-dim RAG + n8n workflow integrity tests
python -m pytest ai-service/tests/ -v
```

---

## Backups, Data Retention & 24-Hour WhatsApp Alerts

- **Backups:** Run `./scripts/backup_db.sh` (pg_dump custom format into `backups/`).
- **Retention Policy:** Run `SELECT * FROM cleanup_ephemeral_kirana_data();` (`db/retention-policy.sql`) to purge expired `n8n_sessions` (`> 30 min`) and `n8n_processed_messages` (`> 7 days`) while preserving order history and append-only audit logs.
- **Shopkeeper Alerts After 24 Hours:** See [docs/WHATSAPP_SHOPKEEPER_TEMPLATE.md](docs/WHATSAPP_SHOPKEEPER_TEMPLATE.md) for the Meta utility template definition required when a shopkeeper has not messaged your test number within 24 hours.
