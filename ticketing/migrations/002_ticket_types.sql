CREATE TABLE ticket_types (
    id UUID PRIMARY KEY,
    current_version INTEGER NOT NULL CHECK (current_version > 0),
    name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120 AND name = btrim(name)),
    normalized_name TEXT GENERATED ALWAYS AS
        (translate(name, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')) STORED,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT ticket_types_normalized_name_key UNIQUE (normalized_name)
);

CREATE TABLE ticket_type_revisions (
    id UUID PRIMARY KEY,
    ticket_type_id UUID NOT NULL REFERENCES ticket_types(id),
    version INTEGER NOT NULL CHECK (version > 0),
    name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120 AND name = btrim(name)),
    amount INTEGER NOT NULL CHECK (amount >= 0),
    currency TEXT NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    validity_duration_seconds INTEGER NOT NULL CHECK (validity_duration_seconds > 0),
    conditions_of_use TEXT NOT NULL CHECK (
        length(conditions_of_use) BETWEEN 1 AND 4000 AND conditions_of_use = btrim(conditions_of_use)
    ),
    permitted_journeys INTEGER NOT NULL CHECK (permitted_journeys > 0),
    is_active BOOLEAN NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    UNIQUE (ticket_type_id, version),
    UNIQUE (ticket_type_id, id),
    UNIQUE (ticket_type_id, version, name)
);

-- The deferred selection permits identity and its first revision in one commit.
-- Including name also prevents current-name uniqueness drifting from the selected terms.
ALTER TABLE ticket_types ADD CONSTRAINT ticket_types_current_revision_fk
    FOREIGN KEY (id, current_version, name)
    REFERENCES ticket_type_revisions(ticket_type_id, version, name)
    DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE ticket_type_creation_requests (
    principal_scope TEXT NOT NULL CHECK (length(principal_scope) > 0),
    idempotency_key TEXT NOT NULL CHECK (idempotency_key ~ '^[!-~]{1,128}$'),
    request_fingerprint TEXT NOT NULL,
    response JSONB NOT NULL,
    location TEXT NOT NULL,
    ticket_type_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (principal_scope, idempotency_key),
    FOREIGN KEY (ticket_type_id, revision_id)
        REFERENCES ticket_type_revisions(ticket_type_id, id) DEFERRABLE INITIALLY DEFERRED
);

CREATE INDEX ticket_types_list_idx ON ticket_types(created_at, id);

CREATE FUNCTION reject_ticket_type_revision_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Ticket type revisions are immutable' USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER ticket_type_revisions_immutable
    BEFORE UPDATE OR DELETE ON ticket_type_revisions
    FOR EACH ROW EXECUTE FUNCTION reject_ticket_type_revision_mutation();
