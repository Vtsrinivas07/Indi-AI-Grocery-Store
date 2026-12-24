-- ============================================================================
-- Indi AI Kirana — Least-Privilege Database Role (kirana_app)
-- Guide Section 11: kirana_app cannot CREATE/DROP tables, rewrite audit logs,
-- or DELETE placed orders.
-- Run via psql with: -v app_password='<password>'
-- ============================================================================

SELECT format('CREATE ROLE kirana_app WITH LOGIN PASSWORD %L', :'app_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kirana_app') \gexec

SELECT format('ALTER ROLE kirana_app WITH LOGIN PASSWORD %L', :'app_password') \gexec

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO kirana_app;

-- Read/write operational tables (NO DELETE on orders or audit logs)
GRANT SELECT, INSERT, UPDATE ON
    stores,
    products,
    store_products,
    purchase_orders,
    customers,
    request_deduplication,
    master_orders,
    store_sub_orders,
    order_items,
    delivery_queue,
    customer_sessions,
    n8n_processed_messages,
    n8n_sessions
TO kirana_app;

-- Explicit DELETE only where state lifecycle requires it (draft claims & cleanup)
GRANT DELETE ON n8n_sessions, customer_sessions, n8n_processed_messages TO kirana_app;

-- Append-only audit log: SELECT & INSERT only (NO UPDATE, NO DELETE)
REVOKE ALL ON order_audit_logs FROM kirana_app;
GRANT SELECT, INSERT ON order_audit_logs TO kirana_app;

-- Views & sequences
GRANT SELECT ON v_active_store_inventory, v_store_order_summary TO kirana_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO kirana_app;
