UPDATE downloads
SET reserved_bytes = 1073741824
WHERE status IN ('queued', 'running') AND reserved_bytes = 0;
