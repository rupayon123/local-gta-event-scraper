CREATE TABLE subscriptions (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  filters_json TEXT NOT NULL CHECK (json_valid(filters_json)),
  confirmed_at INTEGER NOT NULL
);

CREATE TABLE pending_subscriptions (
  email TEXT PRIMARY KEY,
  id TEXT NOT NULL UNIQUE,
  token_hash TEXT NOT NULL UNIQUE,
  filters_json TEXT NOT NULL CHECK (json_valid(filters_json)),
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);

CREATE INDEX pending_subscriptions_expiry ON pending_subscriptions (expires_at);

CREATE TABLE subscription_rate_limits (
  bucket TEXT PRIMARY KEY,
  attempts INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);

CREATE INDEX subscription_rate_limits_expiry ON subscription_rate_limits (expires_at);

CREATE TABLE digest_batches (
  day TEXT PRIMARY KEY,
  payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
  created_at INTEGER NOT NULL,
  completed_at INTEGER
);

CREATE TABLE digest_event_receipts (
  subscription_id TEXT NOT NULL REFERENCES subscriptions (id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  event_ids_json TEXT NOT NULL CHECK (json_valid(event_ids_json)),
  queued_at INTEGER NOT NULL,
  PRIMARY KEY (subscription_id, day)
) WITHOUT ROWID;

CREATE INDEX digest_event_receipts_expiry ON digest_event_receipts (queued_at);
