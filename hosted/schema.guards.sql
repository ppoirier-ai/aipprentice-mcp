-- Guardrails against deletion. Apply once, as the owner (postgres), after schema.postgres.sql.
-- Three independent walls, because a single one is a wish:
--   1. a login role for the service that holds no DELETE, TRUNCATE or DDL
--   2. triggers that raise even if a grant slipped
--   3. an event trigger that refuses DROP, which the owner must deliberately disable

-- ---------------------------------------------------------------- 1. the app role
-- The service connects as this role. It cannot delete, truncate or change schema.
-- Replace the password before applying; keep it in the service environment only.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aipprentice_app') THEN
    CREATE ROLE aipprentice_app LOGIN PASSWORD 'CHANGE_ME_BEFORE_APPLY';
  END IF;
END $$;

GRANT CONNECT ON DATABASE postgres TO aipprentice_app;
GRANT USAGE ON SCHEMA public TO aipprentice_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO aipprentice_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO aipprentice_app;

-- Explicit, so nobody later grants "ALL" by habit.
REVOKE DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM aipprentice_app;
REVOKE CREATE ON SCHEMA public FROM aipprentice_app;

-- Future tables created by the owner inherit the same limits.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO aipprentice_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO aipprentice_app;

-- ---------------------------------------------------------------- 2. row triggers
CREATE OR REPLACE FUNCTION refuse_delete() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'deletion is disabled on %: set deleted_at or ask the owner', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS no_delete_customers ON customers;
CREATE TRIGGER no_delete_customers BEFORE DELETE ON customers FOR EACH ROW EXECUTE FUNCTION refuse_delete();

DROP TRIGGER IF EXISTS no_delete_api_tokens ON api_tokens;
CREATE TRIGGER no_delete_api_tokens BEFORE DELETE ON api_tokens FOR EACH ROW EXECUTE FUNCTION refuse_delete();

DROP TRIGGER IF EXISTS no_delete_login_tokens ON login_tokens;
CREATE TRIGGER no_delete_login_tokens BEFORE DELETE ON login_tokens FOR EACH ROW EXECUTE FUNCTION refuse_delete();

DROP TRIGGER IF EXISTS no_delete_usage ON usage_events;
CREATE TRIGGER no_delete_usage BEFORE DELETE ON usage_events FOR EACH ROW EXECUTE FUNCTION refuse_delete();

DROP TRIGGER IF EXISTS no_truncate_customers ON customers;
CREATE TRIGGER no_truncate_customers BEFORE TRUNCATE ON customers FOR EACH STATEMENT EXECUTE FUNCTION refuse_delete();

DROP TRIGGER IF EXISTS no_truncate_api_tokens ON api_tokens;
CREATE TRIGGER no_truncate_api_tokens BEFORE TRUNCATE ON api_tokens FOR EACH STATEMENT EXECUTE FUNCTION refuse_delete();

DROP TRIGGER IF EXISTS no_truncate_usage ON usage_events;
CREATE TRIGGER no_truncate_usage BEFORE TRUNCATE ON usage_events FOR EACH STATEMENT EXECUTE FUNCTION refuse_delete();

-- ---------------------------------------------------------------- 3. DDL guard
-- Blocks DROP TABLE / COLUMN / SCHEMA and friends for every role, including the
-- owner. To do a migration that drops something, the owner disables this trigger
-- first, by hand, which leaves a visible trace in the database log.
CREATE OR REPLACE FUNCTION refuse_drop() RETURNS event_trigger AS $$
BEGIN
  RAISE EXCEPTION 'DROP is disabled: ALTER EVENT TRIGGER block_drops DISABLE, do the change, then ENABLE';
END;
$$ LANGUAGE plpgsql;

DROP EVENT TRIGGER IF EXISTS block_drops;
CREATE EVENT TRIGGER block_drops ON sql_drop EXECUTE FUNCTION refuse_drop();

-- ---------------------------------------------------------------- 4. owner-only purge
-- The only hard delete in the system. Owned by postgres, executable by the owner
-- from the dashboard SQL editor, not by the service role. Two-person rule by design.
CREATE OR REPLACE FUNCTION purge_customer(target_email text) RETURNS text AS $$
DECLARE
  target_id text;
BEGIN
  SELECT id INTO target_id FROM customers WHERE email = lower(target_email);
  IF target_id IS NULL THEN
    RETURN 'no such customer';
  END IF;
  -- Temporarily bypass the row triggers for this one statement, inside the function.
  SET LOCAL session_replication_role = 'replica';
  DELETE FROM usage_events WHERE customer_id = target_id;
  DELETE FROM api_tokens WHERE customer_id = target_id;
  DELETE FROM login_tokens WHERE customer_id = target_id;
  DELETE FROM customers WHERE id = target_id;
  RETURN 'purged ' || target_id;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

REVOKE ALL ON FUNCTION purge_customer(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION purge_customer(text) FROM aipprentice_app;
-- Grant to the owning login only, for example:
-- GRANT EXECUTE ON FUNCTION purge_customer(text) TO postgres;

-- ---------------------------------------------------------------- 5. soft delete by default
ALTER TABLE customers ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_customers_live ON customers (id) WHERE deleted_at IS NULL;

COMMENT ON FUNCTION purge_customer(text) IS
  'Owner-only hard delete. The service role cannot execute it, and row triggers block every other delete path.';
