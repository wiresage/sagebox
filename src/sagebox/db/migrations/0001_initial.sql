-- Routers. Passwords are NOT stored here: they live in the OS keychain under "router:<id>".
CREATE TABLE routers (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    host TEXT NOT NULL,
    port INTEGER NOT NULL DEFAULT 22,
    username TEXT NOT NULL DEFAULT 'admin',
    tags TEXT NOT NULL DEFAULT '[]',
    region TEXT,
    notes TEXT NOT NULL DEFAULT '',
    host_key_fingerprint TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX routers_title_nocase ON routers (title COLLATE NOCASE);

CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE chat_sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES chat_sessions (id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    tool_name TEXT,
    payload TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX chat_messages_session ON chat_messages (session_id, id);

CREATE TABLE change_requests (
    id TEXT PRIMARY KEY,
    router_id TEXT NOT NULL REFERENCES routers (id) ON DELETE CASCADE,
    session_id TEXT REFERENCES chat_sessions (id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    commands TEXT NOT NULL,
    commands_sha256 TEXT NOT NULL,
    findings TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    safe_mode INTEGER NOT NULL DEFAULT 1,
    output TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX change_requests_router ON change_requests (router_id, created_at);

CREATE TABLE change_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    change_id TEXT NOT NULL REFERENCES change_requests (id) ON DELETE CASCADE,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX change_events_change ON change_events (change_id, id);

-- Generated views the user pinned: A2UI messages plus the catalog they were checked against.
CREATE TABLE views (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    catalog_id TEXT NOT NULL,
    messages TEXT NOT NULL,
    created_at TEXT NOT NULL
);
