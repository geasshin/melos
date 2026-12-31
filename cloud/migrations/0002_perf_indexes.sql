-- Composite indexes to accelerate home, library sorting, resume feed, and album queries on D1.
CREATE INDEX IF NOT EXISTS tracks_lib_added ON tracks(liked, removed_at, added_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS tracks_lib_title ON tracks(liked, removed_at, title COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS plays_ctx_at ON plays(context_kind, context_id, played_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS albums_liked ON albums(liked, id);
