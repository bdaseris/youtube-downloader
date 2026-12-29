ALTER TABLE downloads DROP CONSTRAINT IF EXISTS downloads_status_check;
ALTER TABLE downloads ADD CONSTRAINT downloads_status_check
  CHECK (status IN ('queued','running','done','error','cancelled'));

ALTER TABLE downloads
  -- URLs are normalised to https://www.youtube.com/watch?v=<id> before insertion.
  ADD COLUMN video_id text GENERATED ALWAYS AS (split_part(url, 'v=', 2)) STORED,
  ADD COLUMN title text,
  ADD COLUMN channel text,
  ADD COLUMN description text,
  ADD COLUMN duration integer,
  ADD COLUMN view_count bigint,
  ADD COLUMN upload_date date,
  ADD COLUMN width integer,
  ADD COLUMN height integer,
  ADD COLUMN fps real,
  ADD COLUMN vcodec text,
  ADD COLUMN acodec text,
  ADD COLUMN filesize bigint,
  ADD COLUMN has_thumbnail boolean NOT NULL DEFAULT false,
  ADD COLUMN subtitles_requested text[] NOT NULL DEFAULT '{}',
  ADD COLUMN subtitles text[] NOT NULL DEFAULT '{}',
  ADD COLUMN speed real,
  ADD COLUMN eta integer,
  ADD COLUMN cancel_requested boolean NOT NULL DEFAULT false;

CREATE INDEX IF NOT EXISTS downloads_created_idx ON downloads (created_at DESC, id DESC);
