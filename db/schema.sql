-- ============================================================================
-- Indi AI Kirana — Core Database Schema (12 Backend Tables, 2 Views, 1 Trigger)
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Trigger function for automatic updated_at maintenance
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 2. Stores (Partner Kirana Shops)
CREATE TABLE IF NOT EXISTS stores (
    id                 TEXT PRIMARY KEY,
    name               TEXT NOT NULL,
    owner_phone        TEXT NOT NULL,
    address            TEXT,
    lat                DOUBLE PRECISION NOT NULL,
    lng                DOUBLE PRECISION NOT NULL,
    service_radius_km  DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    min_order_amount   NUMERIC(10,2) NOT NULL DEFAULT 100.00,
    is_active          BOOLEAN NOT NULL DEFAULT true,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_stores_active ON stores(is_active);
CREATE INDEX IF NOT EXISTS idx_stores_owner_phone ON stores(owner_phone);

-- 3. Products (Global Product Catalogue with Multilingual Aliases)
CREATE TABLE IF NOT EXISTS products (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    aliases     TEXT[] NOT NULL DEFAULT '{}',
    category    TEXT NOT NULL DEFAULT 'groceries',
    unit        TEXT NOT NULL DEFAULT 'unit',
    description TEXT,
    is_active   BOOLEAN NOT NULL DEFAULT true,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_products_lower_name ON products(LOWER(name));

-- 4. Store Products (Price & Stock per Kirana Store)
CREATE TABLE IF NOT EXISTS store_products (
    id            SERIAL PRIMARY KEY,
    store_id      TEXT NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    product_id    TEXT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    price         NUMERIC(10,2) NOT NULL CHECK (price >= 0),
    stock_qty     INTEGER NOT NULL DEFAULT 0 CHECK (stock_qty >= 0),
    is_available  BOOLEAN NOT NULL DEFAULT true,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (store_id, product_id)
);

CREATE INDEX IF NOT EXISTS idx_store_products_store ON store_products(store_id);
CREATE INDEX IF NOT EXISTS idx_store_products_product ON store_products(product_id);

-- 5. Purchase Orders (Store Restocking Ledger)
CREATE TABLE IF NOT EXISTS purchase_orders (
    id          TEXT PRIMARY KEY,
    store_id    TEXT NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    product_id  TEXT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    qty         INTEGER NOT NULL CHECK (qty > 0),
    unit_cost   NUMERIC(10,2) NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'received',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. Customers (One row per WhatsApp Phone)
CREATE TABLE IF NOT EXISTS customers (
    id                  SERIAL PRIMARY KEY,
    phone               TEXT UNIQUE NOT NULL,
    name                TEXT,
    preferred_language  TEXT NOT NULL DEFAULT 'English',
    saved_address       TEXT,
    lat                 DOUBLE PRECISION,
    lng                 DOUBLE PRECISION,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. Request Deduplication (Idempotency by WhatsApp Message ID)
CREATE TABLE IF NOT EXISTS request_deduplication (
    request_key       TEXT PRIMARY KEY,
    customer_phone    TEXT NOT NULL,
    master_order_id   TEXT NOT NULL,
    response_payload  JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. Master Orders
CREATE TABLE IF NOT EXISTS master_orders (
    order_id          TEXT PRIMARY KEY,
    customer_id       INTEGER REFERENCES customers(id),
    customer_phone    TEXT NOT NULL,
    delivery_address  TEXT,
    delivery_lat      DOUBLE PRECISION,
    delivery_lng      DOUBLE PRECISION,
    delivery_type     TEXT NOT NULL DEFAULT 'pin',
    payment_method    TEXT NOT NULL DEFAULT 'COD',
    delivery_fee      NUMERIC(10,2) NOT NULL DEFAULT 0.00,
    grand_total       NUMERIC(10,2) NOT NULL,
    overall_status    TEXT NOT NULL DEFAULT 'Pending',
    language          TEXT NOT NULL DEFAULT 'English',
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_master_orders_phone ON master_orders(customer_phone);
CREATE INDEX IF NOT EXISTS idx_master_orders_status ON master_orders(overall_status);

-- 9. Store Sub-Orders (One Part per Shop: M-...-S001, -S002)
CREATE TABLE IF NOT EXISTS store_sub_orders (
    sub_order_id     TEXT PRIMARY KEY,
    master_order_id  TEXT NOT NULL REFERENCES master_orders(order_id) ON DELETE CASCADE,
    store_id         TEXT NOT NULL REFERENCES stores(id),
    subtotal         NUMERIC(10,2) NOT NULL,
    status           TEXT NOT NULL DEFAULT 'Pending',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sub_orders_master ON store_sub_orders(master_order_id);
CREATE INDEX IF NOT EXISTS idx_sub_orders_store ON store_sub_orders(store_id);

-- 10. Order Items (Price Snapshot per Line)
CREATE TABLE IF NOT EXISTS order_items (
    id               SERIAL PRIMARY KEY,
    master_order_id  TEXT NOT NULL REFERENCES master_orders(order_id) ON DELETE CASCADE,
    sub_order_id     TEXT NOT NULL REFERENCES store_sub_orders(sub_order_id) ON DELETE CASCADE,
    product_id       TEXT NOT NULL REFERENCES products(id),
    product_name     TEXT NOT NULL,
    qty              INTEGER NOT NULL CHECK (qty > 0),
    unit_price       NUMERIC(10,2) NOT NULL,
    line_total       NUMERIC(10,2) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_order_items_sub ON order_items(sub_order_id);

-- 11. Delivery Queue (Dispatch Tracking per Sub-Order)
CREATE TABLE IF NOT EXISTS delivery_queue (
    id               SERIAL PRIMARY KEY,
    sub_order_id     TEXT UNIQUE NOT NULL REFERENCES store_sub_orders(sub_order_id) ON DELETE CASCADE,
    store_id         TEXT NOT NULL REFERENCES stores(id),
    dispatch_status  TEXT NOT NULL DEFAULT 'Awaiting Dispatch',
    rider_name       TEXT,
    eta_minutes      INTEGER DEFAULT 25,
    cash_to_collect  NUMERIC(10,2) NOT NULL DEFAULT 0.00,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_delivery_queue_status ON delivery_queue(dispatch_status);

-- 12. Order Audit Logs (Append-Only Event Diary)
CREATE TABLE IF NOT EXISTS order_audit_logs (
    id               BIGSERIAL PRIMARY KEY,
    master_order_id  TEXT NOT NULL,
    sub_order_id     TEXT,
    event_type       TEXT NOT NULL,
    actor            TEXT NOT NULL DEFAULT 'system',
    details          JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_master ON order_audit_logs(master_order_id);

-- 13. Backend Customer Sessions (LangGraph / REST Endpoint State)
CREATE TABLE IF NOT EXISTS customer_sessions (
    phone       TEXT PRIMARY KEY,
    stage       TEXT NOT NULL DEFAULT 'idle',
    context     JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ── Triggers (Using single shared trigger function set_updated_at) ───────────
DROP TRIGGER IF EXISTS trg_stores_updated_at ON stores;
CREATE TRIGGER trg_stores_updated_at BEFORE UPDATE ON stores FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_products_updated_at ON products;
CREATE TRIGGER trg_products_updated_at BEFORE UPDATE ON products FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_store_products_updated_at ON store_products;
CREATE TRIGGER trg_store_products_updated_at BEFORE UPDATE ON store_products FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_customers_updated_at ON customers;
CREATE TRIGGER trg_customers_updated_at BEFORE UPDATE ON customers FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_master_orders_updated_at ON master_orders;
CREATE TRIGGER trg_master_orders_updated_at BEFORE UPDATE ON master_orders FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_sub_orders_updated_at ON store_sub_orders;
CREATE TRIGGER trg_sub_orders_updated_at BEFORE UPDATE ON store_sub_orders FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_delivery_queue_updated_at ON delivery_queue;
CREATE TRIGGER trg_delivery_queue_updated_at BEFORE UPDATE ON delivery_queue FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ── 2 Views ──────────────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW v_active_store_inventory AS
SELECT
    s.id AS store_id,
    s.name AS store_name,
    s.owner_phone,
    s.lat,
    s.lng,
    s.service_radius_km,
    s.min_order_amount,
    p.id AS product_id,
    p.name AS product_name,
    p.aliases,
    p.category,
    p.unit,
    sp.price,
    sp.stock_qty,
    sp.is_available
FROM stores s
JOIN store_products sp ON sp.store_id = s.id
JOIN products p ON p.id = sp.product_id
WHERE s.is_active = true
  AND p.is_active = true
  AND sp.is_available = true;

CREATE OR REPLACE VIEW v_store_order_summary AS
SELECT
    s.id AS store_id,
    s.name AS store_name,
    COUNT(sso.sub_order_id) AS total_sub_orders,
    COALESCE(SUM(CASE WHEN dq.dispatch_status <> 'Delivered' AND sso.status <> 'Cancelled' THEN dq.cash_to_collect ELSE 0 END), 0) AS cash_expected,
    COALESCE(SUM(CASE WHEN dq.dispatch_status = 'Delivered' THEN sso.subtotal ELSE 0 END), 0) AS delivered_value,
    COUNT(CASE WHEN dq.dispatch_status = 'Awaiting Dispatch' THEN 1 END) AS waiting_dispatches
FROM stores s
LEFT JOIN store_sub_orders sso ON sso.store_id = s.id
LEFT JOIN delivery_queue dq ON dq.sub_order_id = sso.sub_order_id
GROUP BY s.id, s.name;
