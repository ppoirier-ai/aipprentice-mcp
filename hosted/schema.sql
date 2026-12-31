-- AIpprentice accounts, tokens and usage. SQLite now, Postgres/Supabase compatible with minor type changes.
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS customers (
  id          TEXT PRIMARY KEY,
  email       TEXT NOT NULL UNIQUE,
  plan        TEXT NOT NULL DEFAULT 'free',
  status      TEXT NOT NULL DEFAULT 'active',
  created_at  TEXT NOT NULL,
  deleted_at  TEXT
);

CREATE TABLE IF NOT EXISTS login_tokens (
  id           TEXT PRIMARY KEY,
  customer_id  TEXT,
  email        TEXT NOT NULL,
  token_hash   TEXT NOT NULL UNIQUE,
  expires_at   TEXT NOT NULL,
  used_at      TEXT,
  created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_tokens (
  id           TEXT PRIMARY KEY,
  customer_id  TEXT NOT NULL REFERENCES customers(id),
  token_hash   TEXT NOT NULL UNIQUE,
  prefix       TEXT NOT NULL,
  label        TEXT,
  scopes       TEXT NOT NULL DEFAULT 'read',
  created_at   TEXT NOT NULL,
  last_used_at TEXT,
  revoked_at   TEXT
);

CREATE TABLE IF NOT EXISTS usage_events (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id   TEXT NOT NULL,
  api_token_id  TEXT NOT NULL,
  tool          TEXT NOT NULL,
  country       TEXT,
  stage         TEXT,
  ok            INTEGER NOT NULL,
  ms            INTEGER NOT NULL,
  created_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_usage_customer_time ON usage_events(customer_id, created_at);
CREATE INDEX IF NOT EXISTS idx_usage_tool ON usage_events(tool);
CREATE INDEX IF NOT EXISTS idx_api_tokens_customer ON api_tokens(customer_id);
