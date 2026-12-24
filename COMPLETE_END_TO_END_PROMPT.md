# Indi Stack — Complete End-to-End Implementation Prompt (Head to Toe)

> Use this file as a complete, self-contained engineering prompt to take the `indi/` repository from its current partial scaffold to a **100% functional, production-ready, end-to-end WhatsApp hyperlocal grocery ordering system** across **Docker, PostgreSQL, Pinecone, FastAPI + LangGraph, Meta WhatsApp Cloud API, n8n (Local & Cloud), Fine-Tuned Parser, Store Owner Flows, Tests, and CI/CD**.

---

## Copy-Paste Prompt

````markdown
You are a senior full-stack AI systems engineer. Your mission is to make the **Indi** hyperlocal WhatsApp grocery ordering platform in `indi/` **100% functional end-to-end (head to toe)**, fixing every bug, disconnected module, dead state transition, security gap, and deployment mismatch in the existing repository, and verifying the entire system with automated tests and end-to-end checks.

---

## 1. Current Repository Baseline (Verified Inventory)

Work inside `indi/` (relative paths below are relative to `indi/`):

- `docker-compose.yml` — defines `postgres` (`postgres:16-alpine`, DB `indi`, user `indi_user`, port `5432`, init scripts `./db/schema.sql` and `./db/seed.sql`) and `agent` (builds `./agent/Dockerfile`, port `8000`, `env_file: .env`, mounts `./models:/app/models`). **Does NOT include `n8n` yet.**
- `.env.example` — defines `POSTGRES_PASSWORD`, `POSTGRES_URL`, `PINECONE_API_KEY`, `PINECONE_INDEX`, `OPENAI_API_KEY`, `HF_MODEL`, `HF_TOKEN`, `FINETUNED_MODEL_DIR`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_VERIFY_TOKEN`, `GUARDRAILS_API_KEY`.
- `db/schema.sql` — enables `pgcrypto`; defines 5 tables: `stores`, `products`, `customers`, `orders`, `sessions`, plus `update_updated_at()` triggers on `stores`, `products`, `orders`.
- `db/seed.sql` — inserts 2 stores (`Fresh Mart Banjara Hills` with `owner_phone = '919876543210'`, and `Ramesh Kirana Store` with `owner_phone = '919876543211'`), and 8 products **only** for `Fresh Mart Banjara Hills`.
- `n8n/workflow.json` — defines `"Indi Customer Order Flow"` with 9 nodes:
  1. `WhatsApp Webhook` (`n_webhook`, `POST /whatsapp`, `responseMode: "responseNode"`)
  2. `Verify & Extract` (`n_extract`, JS Code node)
  3. `Has Message?` (`n_has_msg`, IF node)
  4. `Get Session` (`n_session`, Postgres `executeQuery`)
  5. `Call Indi Agent` (`n_agent`, HTTP POST `http://agent:8000/order`)
  6. `Save Session` (`n_save`, Postgres `executeQuery`)
  7. `Send WhatsApp Reply` (`n_reply`, HTTP POST Meta Graph API `v19.0`)
  8. `Respond 200` (`n_ok`, RespondToWebhook)
  9. `Respond Ignored` (`n_skip`, RespondToWebhook)
- `agent/main.py` — FastAPI app with `lifespan` DB pool (`app.state.pool`), `POST /order` (`OrderRequest` -> `OrderResponse`), `GET /webhook` (Meta hub challenge verification), and `GET /health`.
- `agent/state.py` — `OrderState` TypedDict (`session_state` documented as `idle | awaiting_address | awaiting_store_selection | awaiting_confirmation`), `ParsedItem`, `ProductMatch`, `StoreMatch`.
- `agent/graph.py` — LangGraph `StateGraph` (`order_graph`) with 7 nodes: `guardrails_input`, `parse_order`, `get_location`, `discover_stores`, `match_products`, `build_response`, `guardrails_output`.
- `agent/nodes.py` — implementations of the 7 node functions, using lazy `_llm` (`ChatOpenAI(model="gpt-4o-mini", temperature=0, max_tokens=512)`) and lazy `_pool`.
- `agent/mcp_tools.py` — defines `MCP_TOOLS` (`search_nearby_stores`, `search_products_rag`, `get_customer_session`, `update_customer_session`, `get_customer_location`, `create_order_draft`), **currently never imported or called anywhere**.
- `agent/embeddings.py` — `EmbeddingService` (`DIMENSION = 384`, `MATCH_THRESHOLD = 0.65`, `paraphrase-multilingual-MiniLM-L12-v2`, Pinecone per-`store_id` namespace).
- `agent/guardrails_config.py` — keyword-based `validate_input()` and `validate_output()`.
- `agent/Dockerfile` & `agent/requirements.txt` — Python 3.11-slim, pre-downloads `HF_MODEL`, starts `uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2`.
- `agent/tests/test_nodes.py` — 9 mocked unit tests covering `guardrails_input_node`, `parse_order_node`, `build_response_node`, and `guardrails_output_node`.
- `scripts/embed_catalog.py` — batch embeds Postgres `products` into Pinecone.
- `scripts/finetune.py` — fine-tunes `google/flan-t5-base` on 14 examples (`TRAIN`) into `models/indi-grocery-parser`.
- `.github/workflows/ci.yml` — `test` (Postgres 16 + `db/schema.sql` + `pytest`), `build-push` (GHCR), `deploy` (SSH to `/opt/indi`).

---

## 2. Known Bugs & Disconnected Parts That MUST Be Fixed

Fix every single one of these defects explicitly:

### A. Critical Bugs in `n8n/workflow.json`
1. **New customer dead-end in `Get Session` (`n_session`)**:
   - Currently runs `SELECT ... FROM sessions WHERE phone = '{{ $json.phone }}'` without `alwaysOutputData: true` or a default row fallback. In n8n, a 0-row SQL result emits 0 items and **silently halts execution** before `Call Indi Agent` runs.
   - **Fix**: Set `"alwaysOutputData": true` on `Get Session` AND/OR wrap query with a `UNION ALL` / `COALESCE` fallback or handle empty rows safely before `Call Indi Agent`.
2. **Broken JSON serialization in `Call Indi Agent` (`n_agent`) and `Send WhatsApp Reply` (`n_reply`)**:
   - Both construct JSON via raw template string interpolation (`"{{ ...rawMessage }}"` and `"{{ ...response_text }}"`). Any newline (`\n`), double quote (`"`), or backslash (`\`) breaks JSON syntax. Because `build_response_node` ALWAYS outputs multi-line text with `\n`, **every outbound WhatsApp reply currently fails with malformed JSON**.
   - **Fix**: Build valid JSON expressions using `JSON.stringify(...)` (e.g., `={{ JSON.stringify({ ... }) }}`) so arbitrary Unicode, quotes, and newlines serialize safely.
3. **`Save Session` (`n_save`) discards `context` on every turn**:
   - Currently hardcodes `'{}'` on `INSERT` and runs `ON CONFLICT (phone) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW()` (never updating `context`).
   - **Fix**: Persist BOTH `state` AND `context::jsonb` returned from the agent (`next_session_state` and `next_session_context`) using parameterized Postgres query bindings (`$1`, `$2`, `$3::jsonb`) — **eliminate all SQL string interpolation** (`'{{ ... }}'`) across all Postgres nodes to prevent SQL injection!
4. **WhatsApp location pin messages (`msg.type === "location"`) are dropped**:
   - `Verify & Extract` (`n_extract`) only handles `text` and `interactive`. When a user sends a WhatsApp location pin (`msg.location.latitude`, `msg.location.longitude`, `msg.location.name`, `msg.location.address`), `text` is `""` and `skip: true` routes it to `Respond Ignored`.
   - **Fix**: Extract `location` payloads (`lat`, `lng`, `address`, `name`), `messageId` (`msg.id`), `senderName` (`changes.contacts[0].profile.name`), and handle unsupported media types (`image`, `audio`, `document`, `sticker`) gracefully with a helpful text reply rather than silently ignoring them.
5. **Missing Meta `GET` webhook verification & webhook signature verification**:
   - `WhatsApp Webhook` (`n_webhook`) only accepts `POST /whatsapp`, even though `n_extract` comments mention Meta's `GET` verification. If Meta points directly to n8n (`/webhook/whatsapp`), `GET` verification fails.
   - **Fix**: Add a `GET /whatsapp` Webhook + verification Check + Respond node in `n8n/workflow.json` (validating `hub.mode === "subscribe"` and `hub.verify_token` against configured verify token, returning `hub.challenge` as plain text `200` or `403`). Also validate `X-Hub-Signature-256` when `WHATSAPP_APP_SECRET` is configured.
6. **Meta retry / slow-response & deduplication risk**:
   - Waiting for LLM + Pinecone + Postgres before `Respond 200` risks Meta webhook timeouts and duplicate retries.
   - **Fix**: Deduplicate by WhatsApp `msg.id` (e.g., an `inbound_messages` idempotency table or Postgres `ON CONFLICT DO NOTHING`) AND respond `200 OK` promptly once validated/accepted, plus add an Error handling path so failed agent/DB calls return a polite fallback message to the user instead of failing silently.
7. **n8n Cloud vs. Local portability**:
   - Currently hardcodes `http://agent:8000/order` and `={{ $env.WHATSAPP_TOKEN }}` (which may be blocked/unavailable in n8n Cloud or unconfigured local instances).
   - **Fix**: Support configurable `AGENT_BASE_URL` (via n8n variable / env with clean default `http://agent:8000` for Docker Compose) and proper n8n Header Auth / Bearer credential or variable documentation so the workflow imports cleanly into **both** Local Docker n8n and n8n Cloud.

### B. Incomplete State Machine & Logic Bugs in `agent/`
1. **Multi-turn conversation state machine is broken (`agent/graph.py`, `agent/nodes.py`, `agent/main.py`)**:
   - `order_graph` always executes `guardrails_input -> parse_order -> get_location -> ...` regardless of `session_state`.
   - **`awaiting_address` loops forever**: Turn 1 parses items and asks for area/locality, drops `parsed_items` because `OrderResponse` has no `next_session_context`, and Turn 2 passes the user's address (`"Banjara Hills, Hyderabad"`) into the grocery list parser instead of geocoding it, while never writing `lat`/`lng`/`address` to `customers`!
   - **`awaiting_store_selection` is missing**: When `build_response_node` asks `"Reply with the store number to place your order (e.g. *1*)"`, replying `"1"` runs the grocery parser on `"1"` and loops forever.
   - **`awaiting_confirmation` is missing**: There is no confirmation step, no order creation in `orders`, and `create_order_draft` in `agent/mcp_tools.py` is dead code.
   - **Fix**: Implement a complete state-aware LangGraph router after `guardrails_input`:
     - Handle global intents (`greeting`, `help`, `cancel`, `order_status`, `change_address`) at any state.
     - State `idle`: Parse grocery items -> save `pending_items` in `session_context` -> check customer location -> if missing, transition to `awaiting_address` (preserve `pending_items` in `next_session_context`!).
     - State `awaiting_address`: Accept EITHER WhatsApp GPS `location` (`lat`, `lng`, `address`) OR free-text area/address -> geocode free-text address (e.g., via OpenStreetMap Nominatim `httpx` async call with India country bias + optional Google Maps Geocoding fallback + graceful retry prompt if not found) -> persist `(lat, lng, address)` into `customers` AND `session_context` -> automatically resume `discover_stores -> match_products -> build_response` using the preserved `pending_items`!
     - State `awaiting_store_selection`: Validate choice (`"1"`, `"2"`, or interactive button/list selection `store_<index>` / `store_id`) against `session_context["store_matches"]` -> enforce `meets_minimum` (warn clearly if below `min_order_amount`, allowing customer to add items or switch stores) -> transition to `awaiting_confirmation` showing full itemized summary, store name, delivery address, and total -> ask user to reply `YES` / `CONFIRM` or `CANCEL` (using interactive buttons when possible).
     - State `awaiting_confirmation`: On `confirm`/`yes`, atomically create order in `orders` (`status = 'pending'`), reset `session_state = 'idle'` and clear basket context, send order confirmation with short order reference + `order_id` to customer, AND trigger **Store Owner notification** (`stores.owner_phone`). On `cancel`/`no`, abort cleanly and reset to `idle`.
2. **Store Owner / Merchant Flow is completely missing**:
   - `stores.owner_phone` exists in `db/schema.sql` and `db/seed.sql` but is never used.
   - **Fix**:
     - When a customer confirms an order, notify the store owner on WhatsApp (`owner_phone`) with itemized order details, customer phone/address, total, and action options (`ACCEPT <short_id>`, `REJECT <short_id>`, `DELIVERED <short_id>`, or interactive buttons).
     - Recognize inbound messages from a registered `stores.owner_phone` (or route via a dedicated merchant handler node/endpoint) so shop owners can accept, reject, or mark orders delivered, automatically updating `orders.status` (`pending` -> `confirmed` -> `delivered` | `cancelled`) and notifying the customer on WhatsApp!
3. **CRITICAL Pricing Bug in `match_products_rag_node` (`agent/nodes.py`)**:
   - Currently computes `item["quantity"] * float(meta["price"])` with **zero unit conversion**. Asking for `500 g` of rice priced at `₹85 / kg` charges `500 * 85 = ₹42,500`!
   - **Fix**: Implement deterministic unit conversion (`g` <-> `kg`, `ml` <-> `litre`/`liter`, `piece` <-> `dozen`, handling aliases like `gm`, `grams`, `ltr`, `l`, `pcs`, `dz`). When requested unit and catalog unit are incompatible (e.g., `pack` vs `kg`), either interpret sensibly (treat pack as 1 unit of catalog item and clearly display matched catalog unit in the line item) or flag clearly to the user—never silently multiply mismatched units.
   - Also filter out stores where **zero** requested items are available (`available_count == 0`), returning a clear message instead of asking the user to pick a store with `₹0` basket.
4. **Multilingual Response Gap (`detected_language`)**:
   - `parse_order_node` detects `English | Hindi | Telugu | Tamil | Other`, but `build_response_node` always formats replies in English.
   - **Fix**: Localize/adapt user-facing responses (or use localized templates + lightweight LLM translation/phrasing when needed while preserving exact numeric prices/totals/SKU names) to match `detected_language` (English, Hindi, Telugu, Tamil).
5. **Sync Blocking & Duplicated Connections in `agent/`**:
   - `main.py`, `nodes.py`, and `mcp_tools.py` each create separate `asyncpg` pools; `nodes.py` and `mcp_tools.py` duplicate Haversine SQL; `parse_order_node` and `match_products_rag_node` block the async event loop with synchronous `llm.invoke` and HuggingFace/Pinecone calls.
   - **Fix**: Consolidate into ONE shared lifecycle-managed `asyncpg` pool (`db.py` / `app.state.pool`), reuse `mcp_tools.py` or shared service layer (no duplicated SQL), use `await llm.ainvoke(...)` and `asyncio.to_thread(...)` for CPU/sync Pinecone/embedding calls, and expose `MCP_TOOLS` cleanly (both usable by LangGraph and optionally runnable via an MCP server entrypoint).
6. **Guardrails Bugs (`agent/guardrails_config.py`)**:
   - Rejects valid delivery addresses longer than 60 characters (`len(text) > 60` without grocery keywords fails with `"no grocery signals detected"`).
   - Uses naive substring matching on `OFF_TOPIC_SIGNALS` (`"news"` matches `"Newspapers Colony"`, `"song"` matches street names).
   - Does not actually distinguish `awaiting_address` / `awaiting_store_selection` / `awaiting_confirmation` contexts.
   - **Fix**: Make `validate_input(message, session_state="idle", message_type="text")` state-aware, use word-boundary regex (`\b...\b`) for off-topic/abuse filtering, allow valid addresses/location payloads in `awaiting_address` (or address-change intents), and enforce prompt-injection / PII / output-length safety cleanly.
7. **Structured Output & Fine-Tuned Model Integration (`parse_order_node` & `scripts/finetune.py`)**:
   - `parse_order_node` fails if GPT wraps JSON in markdown code fences; also `scripts/finetune.py` docstring states `parse_order_node` loads `FINETUNED_MODEL_DIR` as fallback, which is not implemented, AND `finetune.py` outputs a JSON list `[...]` instead of `{"lang": ..., "items": [...]}` and lacks Tamil training data.
   - **Fix**: Use Pydantic structured output or fence-stripping JSON parsing; wire optional `FINETUNED_MODEL_DIR` local Seq2Seq fallback cleanly when configured & present on disk (or when OpenAI fails/offline mode is enabled); expand `scripts/finetune.py` corpus to include English, Hindi, Telugu, and Tamil, update `tokenize_fn` to use `text_target=` (removing deprecated `as_target_tokenizer()`), and align output schema with `parse_order_node`.
8. **Imports & Entrypoint (`agent/main.py`)**:
   - Bare imports (`from graph import ...`) break if imported as `agent.main` from repo root. Support running cleanly both inside `agent/` (`uvicorn main:app`) and in tests from either `indi/` or `indi/agent/`.

### C. Database, Seeding & Catalog Embedding Gaps (`db/`, `scripts/`)
1. **`Ramesh Kirana Store` has 0 products in `db/seed.sql`!**
   - Only `Fresh Mart Banjara Hills` gets products, so nearby store comparison always returns 1 populated store and 1 empty store.
   - **Fix**: Seed a rich, realistic catalog (with slightly different pricing/availability/stock!) for **both** `Fresh Mart Banjara Hills` and `Ramesh Kirana Store` (and optionally a 3rd store outside 3km / inside 5km to exercise Haversine radius filtering).
2. **Non-idempotent `products` inserts in `db/seed.sql`**:
   - `products` has no `UNIQUE (store_id, name)` constraint, so running `seed.sql` multiple times duplicates products.
   - **Fix**: Add `UNIQUE (store_id, name)` (or deterministic UUIDs / `ON CONFLICT (store_id, name) DO NOTHING`), add `updated_at` to `customers`, add `delivery_address`, `delivery_lat`, `delivery_lng`, `notes`, `short_code`, `payment_method` to `orders`, and add an `inbound_messages` table (`message_id TEXT PRIMARY KEY`, `phone TEXT`, `received_at TIMESTAMPTZ DEFAULT NOW()`) for WhatsApp webhook idempotency.
3. **`scripts/embed_catalog.py` never writes `products.pinecone_id` back to PostgreSQL**:
   - **Fix**: After upserting vectors (`{store_id}:{product_id}`), update `products.pinecone_id` in PostgreSQL, support `--store-id` and `--dry-run`, batch Pinecone upserts safely, and handle stale/out-of-stock updates cleanly.
4. **No Admin / Merchant Catalog API**:
   - Adding a new store or updating a product price/stock currently requires manual SQL + manual script execution.
   - **Fix**: Add `ADMIN_API_KEY`-protected FastAPI routes (`/admin/stores`, `/admin/products`, `/admin/orders`) that persist changes in Postgres AND immediately upsert/delete the corresponding Pinecone vectors in background/async tasks.

### D. Docker, n8n Orchestration & CI/CD Gaps (`docker-compose.yml`, `.github/workflows/ci.yml`)
1. **`docker-compose.yml` lacks `n8n` and `image:` tag**:
   - `n8n/workflow.json` calls `http://agent:8000/order`, which requires `n8n` to be on the same Docker network as `agent` (for local Docker Compose) OR configured to point at an HTTPS URL (for n8n Cloud).
   - `.github/workflows/ci.yml` `deploy` job runs `docker compose pull agent && docker compose up -d --no-deps agent`, which fails without `image: ghcr.io/<repo>/indi-agent:latest` (lowercased!) in `docker-compose.yml`.
   - **Fix**:
     - Add `n8n` service to `docker-compose.yml` (pinned stable `n8nio/n8n` image, port `5678:5678`, persistent `n8n_data` volume, `depends_on: postgres`, env vars passing `DB_POSTGRESDB_*`, `WHATSAPP_TOKEN`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `AGENT_BASE_URL=http://agent:8000`, `N8N_BLOCK_ENV_ACCESS_IN_NODE=false` or credential setup), plus healthcheck for `agent` (`curl -f http://localhost:8000/health`).
     - Add proper `image: ${INDI_AGENT_IMAGE:-indi-agent:local}` + `build:` in `docker-compose.yml` so local `docker compose up --build` AND VPS `docker compose pull agent` both work seamlessly.
     - Fix `ci.yml` to lowercase `${{ github.repository }}` for GHCR `IMAGE_NAME` compatibility, run linting (`ruff` or syntax check), apply `db/schema.sql` + `db/seed.sql`, run full unit + API + DB integration tests in CI, and validate `n8n/workflow.json` schema/JSON integrity!

---

## 3. Target End-to-End Architecture ("Head to Toe")

Ensure the completed system cleanly executes every flow below:

```
┌─────────────────┐
│  Customer /     │
│  Store Owner    │
│  (WhatsApp)     │
└────────┬────────┘
         │ Meta Cloud API (GET verify / POST webhook + X-Hub-Signature-256)
         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  n8n ("Indi Customer Order Flow")  [Local Docker :5678 OR n8n Cloud]    │
│                                                                         │
│  1. GET /whatsapp ──► Verify hub.verify_token ──► Return hub.challenge  │
│  2. POST /whatsapp ──► Verify signature ──► Extract text/interactive/   │
│                        location/unsupported + msg_id + phoneNumberId    │
│  3. Deduplicate msg_id (Postgres inbound_messages)                      │
│  4. Immediate HTTP 200 OK to Meta (prevents retry storms)               │
│  5. Postgres Get Session (alwaysOutputData + parameterized $1)          │
│  6. HTTP POST {AGENT_BASE_URL}/order (JSON.stringify payload)           │
│  7. Postgres Save Session (parameterized state + context JSONB)         │
│  8. Send WhatsApp Reply to customer (and owner_notifications if any)    │
│  9. Error branch ──► Send polite fallback message + log failure         │
└────────┬────────────────────────────────────────────────────────────────┘
         │ POST /order (x-api-key protected if AGENT_API_KEY set)
         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  Indi Agent (FastAPI :8000 + LangGraph StateGraph)                      │
│                                                                         │
│  guardrails_input ──► route_message                                     │
│    ├── store_owner_command ──► handle_owner_action (accept/reject/done) │
│    ├── help / greeting / status / cancel / reset                        │
│    ├── awaiting_address ──► resolve_location (pin or geocode text)      │
│    │       └──► save customer lat/lng ──► resume pending_items          │
│    ├── awaiting_store_selection ──► select_store ──► order summary      │
│    ├── awaiting_confirmation ──► confirm_order ──► create_order_draft   │
│    │       └──► emit owner_notification payload                         │
│    └── idle / new order ──► parse_order (GPT-4o-mini / Flan-T5 fallback)│
│            ──► get_location ──► discover_stores (Haversine SQL)         │
│            ──► match_products_rag (Pinecone + unit conversion)          │
│            ──► build_response (localized + interactive options)         │
│  ──► guardrails_output ──► OrderResponse(response_text,                 │
│        next_session_state, next_session_context, outbound_messages)     │
└────────┬───────────────────────┬────────────────────────┬───────────────┘
         │                       │                        │
         ▼                       ▼                        ▼
┌─────────────────┐    ┌──────────────────┐    ┌──────────────────────────┐
│ PostgreSQL :5432│    │ Pinecone Vector  │    │ OpenAI / HuggingFace /   │
│ • stores        │    │ • indi-products  │    │ Geocoding (Nominatim)    │
│ • products      │    │ • ns = store_id  │    │ • Multilingual parsing   │
│ • customers     │    │ • MiniLM 384-dim │    │ • Optional Flan-T5       │
│ • orders        │    │ • threshold 0.65 │    │ • Free-text -> lat/lng   │
│ • sessions      │    └──────────────────┘    └──────────────────────────┘
│ • inbound_msgs  │
└─────────────────┘
```

---

## 4. Detailed Implementation Plan (Execute Step by Step)

### Step 1: Environment & Configuration (`.env.example`, `README.md`)
- Update `.env.example` with all required and optional variables clearly grouped and documented:
  - Postgres: `POSTGRES_PASSWORD`, `POSTGRES_URL`
  - Pinecone: `PINECONE_API_KEY`, `PINECONE_INDEX`, `PINECONE_CLOUD` (default `aws`), `PINECONE_REGION` (default `us-east-1`)
  - LLM & Embeddings: `OPENAI_API_KEY`, `OPENAI_MODEL` (default `gpt-4o-mini`), `HF_MODEL`, `HF_TOKEN`, `FINETUNED_MODEL_DIR`
  - WhatsApp & Security: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `AGENT_API_KEY`, `ADMIN_API_KEY`
  - n8n: `N8N_ENCRYPTION_KEY`, `N8N_HOST`, `N8N_PROTOCOL`, `WEBHOOK_URL`, `N8N_BASE_URL` (for Cloud/API provisioning), `N8N_API_KEY` (Public API key), `N8N_OWNER_EMAIL`, `N8N_OWNER_PASSWORD`, `AGENT_BASE_URL`
  - Geocoding: `GEOCODING_PROVIDER` (`nominatim` default, optional `google`), `GOOGLE_MAPS_API_KEY`
- Write a complete `README.md` at `indi/README.md` covering:
  - Architecture diagram
  - Quickstart with Local Docker (`docker compose up --build`)
  - Catalog seeding & Pinecone embedding (`scripts/embed_catalog.py`)
  - Local n8n setup (importing `n8n/workflow.json`, configuring Postgres credentials & Meta webhook via ngrok/Cloudflare Tunnel)
  - n8n Cloud setup (configuring Postgres connection / Agent HTTPS endpoint, n8n Variables/Credentials, Meta Webhook URL)
  - Sample WhatsApp end-to-end conversation walkthrough (customer + store owner)
  - Running tests & fine-tuning

### Step 2: PostgreSQL Schema & Idempotent Seed (`db/schema.sql`, `db/seed.sql`)
- Update `db/schema.sql`:
  - Add `UNIQUE (store_id, name)` constraint on `products` (or `CREATE UNIQUE INDEX IF NOT EXISTS uq_products_store_name ON products(store_id, LOWER(name))`).
  - Add `updated_at TIMESTAMPTZ DEFAULT NOW()` + trigger on `customers`.
  - Add `short_code TEXT`, `delivery_address TEXT`, `delivery_lat DOUBLE PRECISION`, `delivery_lng DOUBLE PRECISION`, `notes TEXT` to `orders`.
  - Add `inbound_messages` table (`message_id TEXT PRIMARY KEY`, `phone TEXT NOT NULL`, `created_at TIMESTAMPTZ DEFAULT NOW()`) for webhook deduplication + index on `created_at`.
  - Ensure all statements are idempotent (`IF NOT EXISTS`, `CREATE OR REPLACE`).
- Update `db/seed.sql`:
  - Seed 3 realistic Hyderabad stores (`Fresh Mart Banjara Hills`, `Ramesh Kirana Store` in Film Nagar, and an edge/farther store e.g. `Green Basket Jubilee Hills` or `Madhapur Supermarket`) with distinct coordinates, radii, and min order amounts.
  - Seed full overlapping + distinct product catalogs with multilingual `aliases` (`English`, `Hindi`, `Telugu`, `Tamil`) across BOTH `Fresh Mart Banjara Hills` and `Ramesh Kirana Store`, using `ON CONFLICT DO NOTHING` so re-running `seed.sql` never duplicates rows.

### Step 3: Shared DB Pool, Unit Normalization, Geocoding & MCP Tools (`agent/`)
- Create a clean shared DB module (e.g., `agent/db.py`) managing a single `asyncpg.Pool` created/closed during FastAPI `lifespan` and lazily initialized if called standalone in scripts/tests.
- Update `agent/mcp_tools.py`:
  - Share the unified pool from `db.py`.
  - Add/align tools: `search_nearby_stores`, `search_products_rag`, `get_customer_session`, `update_customer_session`, `get_customer_location`, `save_customer_location`, `create_order_draft`, `get_latest_customer_order`, `update_order_status`.
  - Expose an optional MCP server runner (e.g. `if __name__ == "__main__":` / `fastmcp` or `mcp` server module) if invoked as a standalone MCP tool server, while keeping `MCP_TOOLS` directly importable by LangChain/LangGraph.
- Implement deterministic unit conversion helper (e.g., `agent/units.py`):
  - Normalize common aliases (`kilogram`/`kgs`/`kg` -> `kg`, `gram`/`grams`/`gm`/`g` -> `g`, `liter`/`liters`/`litre`/`litres`/`l` -> `litre`, `ml`/`millilitre` -> `ml`, `dz`/`dozen`/`dozens` -> `dozen`, `pc`/`pcs`/`piece`/`pieces` -> `piece`, `pkt`/`pack`/`packet` -> `pack`, `bunch`/`bunches` -> `bunch`).
  - Convert requested quantity into the catalog product's unit before computing `line_total = round(converted_qty * price, 2)`:
    - `g` -> `kg`: `/ 1000`; `kg` -> `g`: `* 1000`
    - `ml` -> `litre`: `/ 1000`; `litre` -> `ml`: `* 1000`
    - `piece` -> `dozen`: `/ 12`; `dozen` -> `piece`: `* 12`
  - If incompatible units (e.g., `pack` requested vs `kg` catalog), preserve quantity cleanly as 1x catalog unit multiplier OR record clear unit note (`unit_mismatch` handled gracefully in reply).
- Implement async geocoding helper (e.g., `agent/geocoding.py`):
  - Supports WhatsApp native GPS coordinates directly (no network needed).
  - For free-text addresses (`"Banjara Hills, Hyderabad"`), queries Nominatim (`https://nominatim.openstreetmap.org/search` with proper `User-Agent`, `countrycodes=in`, async `httpx`) or Google Maps Geocoding API if configured, plus deterministic mockability for tests.

### Step 4: Full State-Aware LangGraph Pipeline (`agent/state.py`, `agent/guardrails_config.py`, `agent/nodes.py`, `agent/graph.py`)
- Update `agent/state.py`:
  - Expand `OrderState` to carry:
    - Incoming message metadata: `message_type` (`"text" | "interactive" | "location"`), `sender_name`, `incoming_lat`, `incoming_lng`, `incoming_address`, `phone_number_id`
    - Intent & routing: `intent` (`order | address | store_selection | confirmation | cancel | status | help | owner_action`), `is_store_owner: bool`
    - Session round-trip: `session_state`, `session_context`, `next_session_state`, `next_session_context: dict`
    - Outbound dispatch list: `outbound_messages: list[dict]` (e.g. customer reply + optional store owner notification `{to, text, interactive}`)
- Update `agent/guardrails_config.py`:
  - State-aware `validate_input(message, session_state="idle", message_type="text")`:
    - Always allow `location` messages and interactive replies.
    - Always allow messages when `session_state` is `awaiting_address`, `awaiting_store_selection`, or `awaiting_confirmation` (unless abusive/prompt-injection/off-topic).
    - Use word-boundary regex for off-topic checks instead of substring checks (`\bcricket\b`, `\bweather\b`, `\bnews\b`, etc.).
    - Allow greetings (`hi`, `hello`, `namaste`, `vanakkam`, `namaskaram`) and utility commands (`help`, `status`, `my order`, `cancel`, `change address`) to route properly, and add Tamil grocery keywords to `GROCERY_KEYWORDS` alongside English, Hindi, and Telugu.
  - Enhance `validate_output()` to strip accidental markdown fence artifacts and cap length safely below WhatsApp's 4096-character limit.
- Update `agent/nodes.py` and `agent/graph.py`:
  - Make every node non-blocking (`async def` or `asyncio.to_thread` for blocking HuggingFace/Pinecone calls, `await llm.ainvoke(...)` for LLM calls).
  - Implement clean routing across ALL states:
    1. **Store Owner Action Handler**: If `customer_phone` matches an active row in `stores.owner_phone` AND message is an order action (`ACCEPT <id>`, `REJECT <id>`, `DELIVERED <id>`, or interactive button IDs), update `orders.status`, return confirmation to owner, and enqueue a WhatsApp notification in `outbound_messages` to the customer!
    2. **Utility Intents**:
       - `help` / `greeting` -> friendly onboarding message in user's language (if known) explaining how to send a grocery list or share location.
       - `status` -> query latest order for `customer_phone` and summarize status, store, items, total.
       - `cancel` -> if in `awaiting_*` state, reset to `idle` and clear `session_context`; if customer says `cancel order` with an active `pending` order, cancel it in Postgres and notify store owner.
       - `change_address` -> clear/update address flow by transitioning to `awaiting_address` while preserving any active `pending_items`.
    3. **`idle` (New Order)**:
       - `parse_order_node`: Use `await llm.ainvoke(...)` with fence-safe JSON extraction (and optional local `FINETUNED_MODEL_DIR` Seq2Seq fallback if `FINETUNED_MODEL_DIR` exists on disk and LLM is unavailable/configured as primary/fallback). Save `parsed_items` and `detected_language` into `next_session_context`.
       - `get_customer_location_node`: If `message_type == "location"` with valid coordinates, save to `customers` + `state`; else check `customers` table -> else check `session_context`. If missing, keep `parsed_items` in `next_session_context`, set `next_session_state = "awaiting_address"`, and ask for area or WhatsApp location pin.
    4. **`awaiting_address`**:
       - Resolve either GPS pin (`incoming_lat`/`incoming_lng`) OR free-text address via `geocoding.py`.
       - If geocoding fails, keep `next_session_state = "awaiting_address"` and ask for a clearer landmark/pincode or WhatsApp location pin.
       - On success, upsert `customers` (`lat`, `lng`, `address`), hydrate `parsed_items` from `session_context["pending_items"]`, and immediately run `discover_stores -> match_products -> build_response`! (If `pending_items` is empty, transition to `idle` and ask for their grocery list.)
    5. **`discover_stores_node` + `match_products_rag_node`**:
       - Query active stores within `service_radius_km` via Haversine SQL.
       - Search each store's Pinecone namespace concurrently (`asyncio.gather` + `asyncio.to_thread`), apply unit conversions (`units.py`), skip/flag unavailable items, exclude stores with zero available items, sort by available item coverage + distance + price.
       - Store `store_matches` in `next_session_context` and set `next_session_state = "awaiting_store_selection"`.
    6. **`awaiting_store_selection`**:
       - Parse user's numeric reply (`"1"`, `"2"`, or store name / button ID `select_store_<n>`).
       - Allow user to re-enter a new grocery list seamlessly if they send items instead of a number.
       - Once valid store selected: check `meets_minimum`. If below `min_order_amount`, clearly tell them how much more they need (₹X) and let them add items or pick another store. If valid, store `selected_store` in `next_session_context`, transition to `awaiting_confirmation`, and show clean order summary (`Store`, `Items`, `Total`, `Delivery Address`, `Confirm? YES / NO`).
    7. **`awaiting_confirmation`**:
       - On `yes` / `confirm` / `place order` / `ok`: call `create_order_draft` (persisting `orders` row with `delivery_address`, `delivery_lat`, `delivery_lng`, `items`, `total_amount`, `status='pending'`, `short_code`), reset `next_session_state = "idle"`, clear basket from `next_session_context`, return customer order confirmation, AND append store owner WhatsApp notification to `outbound_messages`!
       - On `no` / `cancel`: reset to `idle` and confirm cancellation.
    8. **Language Adaptation**:
       - Respect `detected_language` (`English`, `Hindi`, `Telugu`, `Tamil`) across key prompts and confirmations while keeping prices, quantities, and store names crisp and accurate.

### Step 5: FastAPI Endpoints & Admin/Catalog API (`agent/main.py`)
- Update `agent/main.py`:
  - Fix imports so module works cleanly from both `indi/agent` and `indi`.
  - Protect `POST /order` with optional `X-API-Key` header check when `AGENT_API_KEY` env var is non-empty.
  - Update `OrderRequest` (`customer_phone`, `raw_message`, `message_type="text"`, `sender_name=""`, `incoming_lat=None`, `incoming_lng=None`, `incoming_address=None`, `session_state="idle"`, `session_context={}`) and `OrderResponse` (`response_text`, `next_session_state`, `next_session_context`, `outbound_messages=[]`).
  - Update `GET /health` to check PostgreSQL connectivity (`SELECT 1`), report graph nodes, and return `"status": "ok"` (or `503` if DB unreachable).
  - Add `/admin/...` endpoints protected by `ADMIN_API_KEY`:
    - `POST /admin/stores`, `GET /admin/stores`
    - `POST /admin/products` (writes Postgres + immediately upserts into Pinecone + updates `products.pinecone_id`), `PATCH /admin/products/{id}` (updates stock/price in Postgres + Pinecone), `DELETE /admin/products/{id}`
    - `GET /admin/orders`, `PATCH /admin/orders/{id}/status`
  - Add `POST /webhooks/whatsapp/dedup` or handle deduplication cleanly inside n8n Postgres node.

### Step 6: n8n Workflow (`n8n/workflow.json`) & Docker Compose (`docker-compose.yml`)
- Rewrite `n8n/workflow.json` cleanly so it is valid n8n workflow JSON importable into **both local n8n and n8n Cloud**:
  - **Branch A (`GET /whatsapp`)**: Meta webhook verification (`hub.mode == "subscribe"` & `hub.verify_token` check -> return plain text `hub.challenge` with `200`, or `403`).
  - **Branch B (`POST /whatsapp`)**:
    1. Webhook Trigger (`POST /whatsapp`, `responseMode: "responseNode"` or immediate `Respond 200` after validation — prefer validating signature + responding `200 OK` immediately so Meta never retries while async processing completes, OR respond at end if <3s; explicitly implement immediate `200` ack after extraction + idempotency check!).
    2. Optional `X-Hub-Signature-256` HMAC-SHA256 verification Code node (active when `WHATSAPP_APP_SECRET` is configured).
    3. `Verify & Extract` Code node: handles `text`, `interactive` (button + list), `location` (lat, lng, address, name), and `unsupported` media types, extracting `msgId`, `phone`, `phoneNumberId`, `senderName`, `messageType`, `rawMessage`, `lat`, `lng`, `address`.
    4. `Has Message?` IF node (`skip !== true`) -> false goes to `Respond Ignored` (`{"status":"ignored"}`).
    5. `Deduplicate Message` Postgres node (`INSERT INTO inbound_messages (message_id, phone) VALUES ($1, $2) ON CONFLICT (message_id) DO NOTHING RETURNING message_id`, parameterized, `alwaysOutputData: true`) -> skip duplicates safely.
    6. `Respond 200` immediately to Meta (`{"status":"ok"}`) BEFORE invoking the AI agent, so Meta never times out or retries.
    7. `Get Session` Postgres node (parameterized `$1`, `alwaysOutputData: true`, returning `state` and `context`).
    8. `Normalize Session` Code/Set step (defaults missing row to `state: "idle"`, `context: {}`).
    9. `Call Indi Agent` HTTP POST (`={{ ($vars.AGENT_BASE_URL || $env.AGENT_BASE_URL || 'http://agent:8000') + '/order' }}`, body built strictly with `={{ JSON.stringify({...}) }}`, timeout `30000`, optional `X-API-Key` header).
    10. `Save Session` Postgres node (parameterized `INSERT INTO sessions (phone, state, context, updated_at) VALUES ($1, $2, $3::jsonb, NOW()) ON CONFLICT (phone) DO UPDATE SET state = EXCLUDED.state, context = EXCLUDED.context, updated_at = NOW()`).
    11. `Expand Outbound Messages` Code node (emits primary customer reply + any store owner/customer notifications from `outbound_messages`).
    12. `Send WhatsApp Reply` HTTP POST to `https://graph.facebook.com/v19.0/{{ phoneNumberId || $vars.WHATSAPP_PHONE_ID || $env.WHATSAPP_PHONE_ID }}/messages` with auth via n8n **Header Auth credential** (works in both Local & n8n Cloud without relying solely on `$env.WHATSAPP_TOKEN`) and body serialized via `={{ JSON.stringify({...}) }}` (supporting plain text and interactive buttons!).
    13. Error-handling branch (`continueErrorOutput` or Error Trigger) so if Agent/DB fails, customer gets `"Sorry, we hit a temporary hiccup. Please try again in a moment."`.
  - **Local vs. n8n Cloud compatibility**: Document and support both modes cleanly:
    - *Local Docker n8n*: `AGENT_BASE_URL=http://agent:8000`, Postgres host `postgres:5432`, Meta webhook exposed via ngrok/Cloudflare Tunnel.
    - *n8n Cloud*: `AGENT_BASE_URL=https://<public-agent-host>`, Postgres pointing to TLS-enabled DB host, n8n Header Auth credentials (`WHATSAPP_TOKEN`, optional `AGENT_API_KEY`), and n8n Variables (`AGENT_BASE_URL`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_PHONE_ID`).
- Update `docker-compose.yml`:
  - Keep `postgres` (`postgres:16-alpine`) and `agent` (`image: ${INDI_AGENT_IMAGE:-indi-agent:local}` + `build: ./agent` + healthcheck).
  - Add `n8n` service (`image: n8nio/n8n:1.76.1` pinned stable release, port `5678:5678`, persistent `n8n_data:/home/node/.n8n` volume, `depends_on` `postgres` + `agent` healthy, healthcheck on `http://localhost:5678/healthz`, passes `N8N_ENCRYPTION_KEY`, `WEBHOOK_URL`, `AGENT_BASE_URL=http://agent:8000`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_PHONE_ID`, and `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`).
- Add **Hands-Free n8n Provisioning Script (`scripts/bootstrap_n8n.py`)** so a terminal CLI agent (like Gemini CLI) can create the entire running n8n instance, credentials, workflow nodes, and active webhooks **with zero browser/UI clicks**:
  - **`--mode local` (Docker Compose CLI)**:
    1. Wait for `n8n` (`/healthz`) and `agent` (`/health`) to report `200 OK`.
    2. Initialize owner account headlessly if fresh (`POST http://localhost:5678/rest/owner/setup` with `N8N_OWNER_EMAIL`/`N8N_OWNER_PASSWORD`, gracefully skipping if already initialized).
    3. Generate a temporary plaintext credential array JSON (`id: "1"` `"Indi Postgres"` `type: "postgres"`, plus `httpHeaderAuth` credentials for WhatsApp Bearer token & optional Agent API key), import via `docker compose exec -T n8n n8n import:credentials --input=/tmp/creds.json`, and immediately delete the temp file from host and container.
    4. Import `n8n/workflow.json` via `docker compose exec -T n8n n8n import:workflow --input=/tmp/workflow.json` (idempotently avoiding duplicate workflows on re-run) and activate via `docker compose exec -T n8n n8n update:workflow --all --active=true`.
    5. Restart `n8n` if needed (`docker compose restart n8n`) and wait for `/healthz` so the production webhook routes (`GET` & `POST /webhook/whatsapp`) are live immediately.
  - **`--mode cloud` (n8n Public REST API v1)**:
    1. Authenticate with `X-N8N-API-KEY: $N8N_API_KEY` against `$N8N_BASE_URL/api/v1/...`.
    2. Provision Postgres & HTTP Header Auth credentials via `POST /api/v1/credentials` and inject their returned IDs into an in-memory copy of `n8n/workflow.json`.
    3. Upsert `"Indi Customer Order Flow"` (`POST /api/v1/workflows` or `PUT /api/v1/workflows/{id}`) and activate it (`POST /api/v1/workflows/{id}/activate`) so the cloud production webhook URL is live immediately.

### Step 7: Embeddings & Fine-Tuning Scripts (`scripts/`)
- Update `scripts/embed_catalog.py`:
  - Support `--store-id` filter and batching.
  - Persist `pinecone_id = f"{store_id}:{product_id}"` back to `products.pinecone_id` in Postgres.
  - Handle gracefully when `PINECONE_API_KEY` or DB connection fails with clear diagnostics.
- Update `scripts/finetune.py`:
  - Expand `TRAIN` corpus to cover **English, Hindi, Telugu, and Tamil** (at least 40+ realistic examples including mixed-script / transliterated phrases and varied units).
  - Match exact target JSON schema `{"lang": "...", "items": [...]}`.
  - Replace deprecated `tokenizer.as_target_tokenizer()` with `text_target=...`.
  - Wire `parse_order_node` in `agent/nodes.py` to support optional local `FINETUNED_MODEL_DIR` fallback when present.

### Step 8: Automated Testing & CI/CD (`agent/tests/`, `.github/workflows/ci.yml`)
- Expand `agent/tests/` to cover every layer without external network dependencies or paid API keys (mocked LLM / Pinecone / Nominatim / Meta, plus Postgres integration tests guarded gracefully or run against CI/local Postgres):
  1. `test_units.py`: `g<->kg`, `ml<->litre`, `piece<->dozen`, mismatched units, aliases.
  2. `test_guardrails.py`: short replies, grocery keywords, Hindi/Telugu/Tamil, long addresses (`>60` chars), word-boundary off-topic checks (e.g. `"Newspapers Colony"` must pass), state-aware rules.
  3. `test_nodes.py` & `test_flow.py`: full multi-turn end-to-end graph simulations:
     - New customer without address -> `awaiting_address` (items preserved!) -> sends text address -> geocoded & saved -> stores discovered -> products matched -> `awaiting_store_selection` -> selects `"1"` -> `awaiting_confirmation` -> confirms `"yes"` -> order inserted + owner notification emitted + session reset to `idle`.
     - Customer sends WhatsApp GPS location pin directly -> location saved & order processed in 1 turn.
     - Store owner replies `ACCEPT <short_code>` / `DELIVERED <short_code>` -> order status updated + customer notified.
     - Minimum order not met warning, empty store match filtering, cancel/help/status commands.
  4. `test_api.py`: FastAPI `TestClient` / `AsyncClient` tests for `GET /health`, `GET /webhook`, `POST /order`, and `/admin/*` endpoints.
  5. `test_workflow_json.py`: Validates `n8n/workflow.json` structural integrity (valid JSON, no raw SQL string interpolation in Postgres nodes, `alwaysOutputData: true` on `Get Session`, `JSON.stringify` in HTTP bodies, `GET` + `POST` webhooks present).
- Update `.github/workflows/ci.yml`:
  - Lowercase `IMAGE_NAME` for GHCR compatibility.
  - Run `pytest` (including Postgres schema + seed application against the CI `postgres` service).
  - Build Docker image & smoke-test container healthcheck.
  - Keep `deploy` job compatible with `docker-compose.yml` (`image:` field).

---

## 5. Verification Checklist (Must Pass Before Finishing)

After implementing everything, run and verify all of the following:

1. **Static & Schema Checks**:
   - Validate `n8n/workflow.json` parses cleanly and passes `test_workflow_json.py`.
   - Validate `docker compose config` succeeds with `.env` / `.env.example` values.
2. **Database Verification**:
   - Load `db/schema.sql` and `db/seed.sql` twice in a row into Postgres (`indi`) to prove 100% idempotency (`0` errors, no duplicate products).
3. **Python Test Suite**:
   - Run `pytest -v` in `agent/` — **100% pass, 0 skipped assertions on core tests**.
4. **Hands-Free End-to-End Local Smoke Test (CLI Only — Zero Manual UI Steps)**:
   - Start stack (`docker compose up -d --build`).
   - Verify `GET http://localhost:8000/health` returns `200 OK` with `"status": "ok"`.
   - Run `python scripts/bootstrap_n8n.py --mode local` to automatically provision credentials, import `n8n/workflow.json`, and activate all workflow nodes hands-free.
   - Verify via `curl` / `httpx` against `http://localhost:5678`:
     - `GET /webhook/whatsapp?hub.mode=subscribe&hub.verify_token=...&hub.challenge=12345` -> returns `12345` (`200 OK`).
     - `POST /webhook/whatsapp` -> run an automated multi-turn webhook simulation (new customer order -> address -> store selection -> confirmation -> store owner accept), verifying Postgres `sessions` & `orders` rows are created and updated cleanly.
5. **Do-Not-Break Rules**:
   - Do not hardcode secrets, tokens, or passwords in code or `n8n/workflow.json`.
   - Preserve existing comments and clean modular boundaries.
   - Keep `MCP_TOOLS`, `EmbeddingService`, `OrderState`, and `db/schema.sql` backward-compatible where documented, updating tests alongside any intentional interface changes.
````
