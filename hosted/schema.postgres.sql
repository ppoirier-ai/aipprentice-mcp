-- AIpprentice accounts, tokens and usage. Postgres / Supabase.
-- Apply with: tools python hosted/apply_schema.py  (or psql -f)

CREATE TABLE IF NOT EXISTS customers (
  id          TEXT PRIMARY KEY,
  email       TEXT NOT NULL UNIQUE,
  plan        TEXT NOT NULL DEFAULT 'free',
  status      TEXT NOT NULL DEFAULT 'active',
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at  TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS login_tokens (
  id           TEXT PRIMARY KEY,
  customer_id  TEXT REFERENCES customers(id),
  email        TEXT NOT NULL,
  token_hash   TEXT NOT NULL UNIQUE,
  expires_at   TIMESTAMPTZ NOT NULL,
  used_at      TIMESTAMPTZ,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS api_tokens (
  id           TEXT PRIMARY KEY,
  customer_id  TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
  token_hash   TEXT NOT NULL UNIQUE,
  prefix       TEXT NOT NULL,
  label        TEXT,
  scopes       TEXT NOT NULL DEFAULT 'read',
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_used_at TIMESTAMPTZ,
  revoked_at   TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS usage_events (
  id            BIGSERIAL PRIMARY KEY,
  customer_id   TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
  api_token_id  TEXT NOT NULL,
  tool          TEXT NOT NULL,
  country       TEXT,
  stage         TEXT,
  ok            SMALLINT NOT NULL,
  ms            INTEGER NOT NULL,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_usage_customer_time ON usage_events(customer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_usage_tool ON usage_events(tool);
CREATE INDEX IF NOT EXISTS idx_api_tokens_customer ON api_tokens(customer_id);
CREATE INDEX IF NOT EXISTS idx_login_tokens_hash ON login_tokens(token_hash);

-- Row level security: the browser never talks to these tables. The hosted
-- service uses the service role server side, so RLS is a second wall, not the
-- only one. Deny by default to anon and authenticated keys.
ALTER TABLE customers    ENABLE ROW LEVEL SECURITY;
ALTER TABLE login_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE api_tokens   ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_events ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS deny_anon_customers ON customers;
CREATE POLICY deny_anon_customers ON customers FOR ALL TO anon, authenticated USING (false) WITH CHECK (false);

DROP POLICY IF EXISTS deny_anon_login_tokens ON login_tokens;
CREATE POLICY deny_anon_login_tokens ON login_tokens FOR ALL TO anon, authenticated USING (false) WITH CHECK (false);

DROP POLICY IF EXISTS deny_anon_api_tokens ON api_tokens;
CREATE POLICY deny_anon_api_tokens ON api_tokens FOR ALL TO anon, authenticated USING (false) WITH CHECK (false);

DROP POLICY IF EXISTS deny_anon_usage ON usage_events;
CREATE POLICY deny_anon_usage ON usage_events FOR ALL TO anon, authenticated USING (false) WITH CHECK (false);

-- Retention helper: run monthly. Query text is never stored, only tool, country, stage.
-- DELETE FROM usage_events WHERE created_at < now() - interval '24 months';
