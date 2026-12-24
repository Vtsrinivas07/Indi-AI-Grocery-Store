-- ============================================================================
-- Indi AI Kirana — n8n Workflow State & Deduplication Tables (2 Tables)
-- ============================================================================

-- 13. Deduplication + Rate Limit Table (15 messages per 10 minutes per phone)
CREATE TABLE IF NOT EXISTS n8n_processed_messages (
    message_id   TEXT PRIMARY KEY,
    phone        TEXT NOT NULL,
    received_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_n8n_msg_phone_time
    ON n8n_processed_messages (phone, received_at DESC);

-- 14. n8n Conversation State / Waiting Drafts (30-minute TTL)
CREATE TABLE IF NOT EXISTS n8n_sessions (
    phone       TEXT PRIMARY KEY,
    stage       TEXT NOT NULL CHECK (stage IN ('AWAITING_ADDRESS', 'AWAITING_CONFIRMATION')),
    draft       JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_n8n_sessions_updated
    ON n8n_sessions (updated_at);
