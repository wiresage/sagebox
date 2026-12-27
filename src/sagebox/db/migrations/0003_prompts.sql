-- The owner's additions to the assistant's instructions. SageBox's own instructions are not here and cannot be changed.

CREATE TABLE prompts (
    id TEXT PRIMARY KEY,
    -- "system" is added to the system prompt of every chat, "pre" is given once at the start of a chat.
    kind TEXT NOT NULL CHECK (kind IN ('system', 'pre')),
    -- For a shipped default, its name in the code; NULL for one the owner wrote.
    default_key TEXT UNIQUE,
    -- NULL means the shipped text of the default, so an unedited default follows new releases.
    title TEXT,
    body TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    position INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);

-- The owner's prompts a chat started with, as JSON. A change takes effect in new chats; an older chat keeps what it began with.
ALTER TABLE chat_sessions ADD COLUMN instructions TEXT;
