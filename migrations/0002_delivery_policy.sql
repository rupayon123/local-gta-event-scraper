-- A priority address can hold a spot before confirming a subscription.
-- Only rows in subscriptions confer permission to receive event alerts.
CREATE TABLE delivery_policy (
  email TEXT PRIMARY KEY,
  mode TEXT NOT NULL CHECK (mode IN ('priority', 'paused')),
  updated_at INTEGER NOT NULL
);
