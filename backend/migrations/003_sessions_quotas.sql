CREATE TABLE IF NOT EXISTS sessions (
  id uuid PRIMARY KEY,
  token_hash bytea NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE downloads DROP CONSTRAINT IF EXISTS downloads_status_check;
ALTER TABLE downloads ADD CONSTRAINT downloads_status_check
  CHECK (status IN ('queued','running','done','error','cancelled','expired'));

ALTER TABLE downloads
  ADD COLUMN IF NOT EXISTS session_id uuid REFERENCES sessions(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS client_ip inet,
  ADD COLUMN IF NOT EXISTS expires_at timestamptz,
  ADD COLUMN IF NOT EXISTS reserved_bytes bigint NOT NULL DEFAULT 0;

UPDATE downloads
SET expires_at = created_at + interval '7 days'
WHERE status = 'done' AND expires_at IS NULL;

UPDATE downloads
SET reserved_bytes = 1073741824
WHERE status IN ('queued', 'running') AND reserved_bytes = 0;

CREATE INDEX IF NOT EXISTS downloads_session_created_idx ON downloads (session_id, created_at DESC);
CREATE INDEX IF NOT EXISTS downloads_client_ip_created_idx ON downloads (client_ip, created_at DESC);
CREATE INDEX IF NOT EXISTS downloads_expires_done_idx ON downloads (expires_at) WHERE status = 'done';
