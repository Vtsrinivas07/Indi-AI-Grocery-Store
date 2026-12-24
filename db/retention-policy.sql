-- ============================================================================
-- Indi AI Kirana — Data Retention & Cleanup Policy (Guide Section 15)
-- Removes expired n8n drafts (> 30 min) and old deduplication logs (> 7 days)
-- without touching financial order records or append-only audit logs.
-- ============================================================================

CREATE OR REPLACE FUNCTION cleanup_ephemeral_kirana_data()
RETURNS TABLE (
    expired_sessions_deleted BIGINT,
    old_messages_deleted BIGINT
) AS $$
DECLARE
    v_sessions BIGINT := 0;
    v_messages BIGINT := 0;
BEGIN
    DELETE FROM n8n_sessions
    WHERE updated_at < NOW() - INTERVAL '30 minutes';
    GET DIAGNOSTICS v_sessions = ROW_COUNT;

    DELETE FROM n8n_processed_messages
    WHERE received_at < NOW() - INTERVAL '7 days';
    GET DIAGNOSTICS v_messages = ROW_COUNT;

    RETURN QUERY SELECT v_sessions, v_messages;
END;
$$ LANGUAGE plpgsql;
