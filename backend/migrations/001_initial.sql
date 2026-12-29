CREATE TABLE IF NOT EXISTS downloads (
 id uuid PRIMARY KEY, url text NOT NULL, format text NOT NULL CHECK(format IN ('mp4','webm','mp3')),
 quality integer NOT NULL, status text NOT NULL CHECK(status IN ('queued','running','done','error')) DEFAULT 'queued',
 progress real NOT NULL DEFAULT 0, message text NOT NULL DEFAULT 'Na fila', filename text,
 attempts integer NOT NULL DEFAULT 0, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS downloads_queue_idx ON downloads(status,created_at);
