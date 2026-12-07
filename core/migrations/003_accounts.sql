-- Accounts (TD-010). Deletion anonymises the row: personal fields are cleared, deleted_at is set and the
-- id stays, because other components reference it in their history. No notification contact data yet.
CREATE TABLE accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NULL,
    password_hash TEXT NULL,
    role TEXT NOT NULL,
    display_name TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ NULL,
    CONSTRAINT accounts_role_check CHECK (role IN ('passenger', 'staff')),
    CONSTRAINT accounts_active_has_credentials_check
        CHECK (deleted_at IS NOT NULL OR (email IS NOT NULL AND password_hash IS NOT NULL)),
    CONSTRAINT accounts_deleted_is_anonymised_check
        CHECK (deleted_at IS NULL OR (email IS NULL AND password_hash IS NULL AND display_name IS NULL))
);

-- Emails are unique regardless of case; anonymised rows (email NULL) do not collide.
CREATE UNIQUE INDEX accounts_email_lower_key ON accounts (lower(email));
