-- The service login role: everything except the ability to delete or change schema.
-- Apply after schema.postgres.sql. Idempotent.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aipprentice_app') THEN
    CREATE ROLE aipprentice_app LOGIN PASSWORD 'REPLACE_ME';
  END IF;
END $$;

GRANT CONNECT ON DATABASE postgres TO aipprentice_app;
GRANT USAGE ON SCHEMA public TO aipprentice_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO aipprentice_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO aipprentice_app;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO aipprentice_app;

REVOKE DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM aipprentice_app;
REVOKE CREATE ON SCHEMA public FROM aipprentice_app;

ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO aipprentice_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO aipprentice_app;

-- RLS is enabled with deny-all for anon/authenticated. The app role needs its own
-- policies, and they deliberately cover SELECT, INSERT and UPDATE only: no DELETE
-- policy means even a future accidental grant still cannot delete a row.
DROP POLICY IF EXISTS app_select_customers ON customers;
CREATE POLICY app_select_customers ON customers FOR SELECT TO aipprentice_app USING (true);
DROP POLICY IF EXISTS app_insert_customers ON customers;
CREATE POLICY app_insert_customers ON customers FOR INSERT TO aipprentice_app WITH CHECK (true);
DROP POLICY IF EXISTS app_update_customers ON customers;
CREATE POLICY app_update_customers ON customers FOR UPDATE TO aipprentice_app USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS app_select_api_tokens ON api_tokens;
CREATE POLICY app_select_api_tokens ON api_tokens FOR SELECT TO aipprentice_app USING (true);
DROP POLICY IF EXISTS app_insert_api_tokens ON api_tokens;
CREATE POLICY app_insert_api_tokens ON api_tokens FOR INSERT TO aipprentice_app WITH CHECK (true);
DROP POLICY IF EXISTS app_update_api_tokens ON api_tokens;
CREATE POLICY app_update_api_tokens ON api_tokens FOR UPDATE TO aipprentice_app USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS app_select_login_tokens ON login_tokens;
CREATE POLICY app_select_login_tokens ON login_tokens FOR SELECT TO aipprentice_app USING (true);
DROP POLICY IF EXISTS app_insert_login_tokens ON login_tokens;
CREATE POLICY app_insert_login_tokens ON login_tokens FOR INSERT TO aipprentice_app WITH CHECK (true);
DROP POLICY IF EXISTS app_update_login_tokens ON login_tokens;
CREATE POLICY app_update_login_tokens ON login_tokens FOR UPDATE TO aipprentice_app USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS app_select_usage_events ON usage_events;
CREATE POLICY app_select_usage_events ON usage_events FOR SELECT TO aipprentice_app USING (true);
DROP POLICY IF EXISTS app_insert_usage_events ON usage_events;
CREATE POLICY app_insert_usage_events ON usage_events FOR INSERT TO aipprentice_app WITH CHECK (true);
DROP POLICY IF EXISTS app_update_usage_events ON usage_events;
CREATE POLICY app_update_usage_events ON usage_events FOR UPDATE TO aipprentice_app USING (true) WITH CHECK (true);

-- Soft delete, so the application never needs a hard delete.
ALTER TABLE customers ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_customers_live ON customers (id) WHERE deleted_at IS NULL;
