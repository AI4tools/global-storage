-- resource-hub 文件资源库 schema（从原 res.py 的 SCHEMA 抽取，字段完全一致）
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS roots(
  id INTEGER PRIMARY KEY, label TEXT UNIQUE, path TEXT, added TEXT
);

CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY,
  root_id INTEGER NOT NULL REFERENCES roots(id),
  rel TEXT NOT NULL,
  abspath TEXT NOT NULL,
  name TEXT NOT NULL,
  ext TEXT,
  size INTEGER,
  mtime TEXT,
  mtime_ns INTEGER,
  kind TEXT, domain TEXT, source TEXT,
  phash TEXT, fhash TEXT,
  dup_group TEXT, dup_keep INTEGER DEFAULT 0, dup_scope TEXT,
  present INTEGER DEFAULT 1,
  first_seen TEXT, last_seen TEXT,
  note TEXT,
  origin TEXT NOT NULL DEFAULT 'scan',
  confidence REAL NOT NULL DEFAULT 0,
  verified INTEGER NOT NULL DEFAULT 0,
  UNIQUE(root_id, rel)
);
CREATE INDEX IF NOT EXISTS ix_files_kind ON files(kind);
CREATE INDEX IF NOT EXISTS ix_files_domain ON files(domain);
CREATE INDEX IF NOT EXISTS ix_files_source ON files(source);
CREATE INDEX IF NOT EXISTS ix_files_size ON files(size DESC);
CREATE INDEX IF NOT EXISTS ix_files_phash ON files(phash);
CREATE INDEX IF NOT EXISTS ix_files_present ON files(present);

CREATE TABLE IF NOT EXISTS tags(
  id INTEGER PRIMARY KEY, name TEXT UNIQUE, created TEXT
);
CREATE TABLE IF NOT EXISTS file_tags(
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
  PRIMARY KEY(file_id, tag_id)
);

CREATE TABLE IF NOT EXISTS archive_entries(
  id INTEGER PRIMARY KEY,
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  name TEXT, usize INTEGER, csize INTEGER, method TEXT
);
CREATE INDEX IF NOT EXISTS ix_ae_file ON archive_entries(file_id);

CREATE TABLE IF NOT EXISTS scans(
  id INTEGER PRIMARY KEY, started TEXT, finished TEXT, root TEXT,
  nfiles INTEGER, nbytes INTEGER, added INTEGER, changed INTEGER,
  missing INTEGER, seconds REAL, note TEXT
);

CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
  name, rel, extra, tokenize='trigram'
);
