-- depends: 002_application_privileges

CREATE TABLE ticket_types (
    ticket_type_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE ticket_type_revisions (
    revision_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_type_id UUID NOT NULL REFERENCES ticket_types,
    revision INTEGER NOT NULL CHECK (revision > 0),
    name TEXT NOT NULL CHECK (btrim(name) <> ''),
    amount INTEGER NOT NULL CHECK (amount >= 0),
    currency TEXT NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    validity_minutes INTEGER NOT NULL CHECK (validity_minutes > 0),
    permitted_journeys INTEGER NOT NULL CHECK (permitted_journeys > 0),
    conditions TEXT NOT NULL CHECK (btrim(conditions) <> ''),
    UNIQUE (ticket_type_id, revision)
);

CREATE TABLE purchases (
    purchase_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id UUID NOT NULL,
    revision_id UUID NOT NULL REFERENCES ticket_type_revisions,
    amount INTEGER NOT NULL CHECK (amount >= 0),
    currency TEXT NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    idempotency_key TEXT NOT NULL CHECK (idempotency_key <> ''),
    purchased_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'completed', 'failed')),
    UNIQUE (account_id, idempotency_key),
    UNIQUE (purchase_id, account_id)
);

CREATE TABLE tickets (
    ticket_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    purchase_id UUID NOT NULL UNIQUE,
    account_id UUID NOT NULL,
    state TEXT NOT NULL CHECK (btrim(state) <> ''),
    remaining_journeys INTEGER NOT NULL CHECK (remaining_journeys >= 0),
    valid_from TIMESTAMPTZ NOT NULL,
    valid_until TIMESTAMPTZ NOT NULL CHECK (valid_until > valid_from),
    FOREIGN KEY (purchase_id, account_id) REFERENCES purchases (purchase_id, account_id),
    UNIQUE (ticket_id, account_id)
);

CREATE TABLE validations (
    validation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL,
    account_id UUID NOT NULL,
    idempotency_key TEXT NOT NULL CHECK (idempotency_key <> ''),
    trip_id UUID NOT NULL REFERENCES trip_read_model,
    stop_id UUID NOT NULL,
    line_id UUID NOT NULL,
    validated_at TIMESTAMPTZ NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('accepted', 'rejected')),
    reason_code TEXT,
    CHECK ((decision = 'accepted' AND reason_code IS NULL) OR
           (decision = 'rejected' AND reason_code IS NOT NULL AND
            reason_code ~ '^[A-Z][A-Z0-9]*(_[A-Z0-9]+)*$')),
    FOREIGN KEY (ticket_id, account_id) REFERENCES tickets (ticket_id, account_id),
    UNIQUE (account_id, idempotency_key),
    UNIQUE (validation_id, trip_id, decision)
);

CREATE INDEX validations_trip_time_idx ON validations (trip_id, validated_at);

CREATE TABLE trip_occupancy_observations (
    observation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id UUID NOT NULL REFERENCES trip_read_model,
    version BIGINT NOT NULL CHECK (version > 0),
    observed_at TIMESTAMPTZ NOT NULL,
    occupancy INTEGER NOT NULL CHECK (occupancy >= 0),
    capacity INTEGER NOT NULL CHECK (capacity > 0 AND occupancy <= capacity),
    validation_id UUID UNIQUE,
    -- The composite reference restricts boarding contributions to accepted validations of this trip.
    decision TEXT NOT NULL DEFAULT 'accepted' CHECK (decision = 'accepted'),
    FOREIGN KEY (validation_id, trip_id, decision)
        REFERENCES validations (validation_id, trip_id, decision),
    UNIQUE (trip_id, version)
);

REVOKE UPDATE, DELETE ON ticket_type_revisions, validations, trip_occupancy_observations
    FROM ticketing_app;
