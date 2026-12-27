-- Only server mode writes these. The desktop keeps its secrets in the OS keychain and has no login.

-- The owner's password as a scrypt hash, set with "sagebox set-password". A mounted password file is used instead when given.
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Router passwords and provider keys, each sealed with AES-256-GCM. The key is never in this file or next to it.
CREATE TABLE server_secrets (
    name TEXT PRIMARY KEY,
    nonce BLOB NOT NULL,
    ciphertext BLOB NOT NULL
);
