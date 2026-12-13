-- Application accounts for the local SQLite database.
-- Passwords are scrypt hashes written by the backend.
-- Sessions are JWTs signed with JWT_SECRET.
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE
        CHECK (email = lower(email)),
    password_hash TEXT NOT NULL,
    full_name TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS users_email_idx ON users(email);
