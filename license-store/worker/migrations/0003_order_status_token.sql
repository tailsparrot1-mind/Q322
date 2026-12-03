-- Orders created after this migration receive an opaque status token.
-- Only its SHA-256 hash is persisted; the raw token is returned once at checkout.
ALTER TABLE orders ADD COLUMN status_token_hash TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_status_token_hash
  ON orders(status_token_hash)
  WHERE status_token_hash IS NOT NULL;
