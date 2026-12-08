-- Subscriptions and notification preferences (add-subscriptions-and-preferences, TD-001, TD-003, TD-006).
-- Account, line, stop and trip ids come from core. There are no foreign keys, because those rows live in
-- core's database (NFR-ARC-04).
CREATE TABLE subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id UUID NOT NULL,
    target_type TEXT NOT NULL,
    target_id UUID NOT NULL,
    active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT subscriptions_target_type_check CHECK (target_type IN ('line', 'stop', 'trip')),
    -- One subscription per passenger and target, also under retries and concurrent requests (invariant 4).
    CONSTRAINT subscriptions_account_target_key UNIQUE (account_id, target_type, target_id)
);

-- Matching (#43) looks subscriptions up by target; per-account queries use the unique constraint's index.
CREATE INDEX subscriptions_target_idx ON subscriptions (target_type, target_id);

-- A CHECK constraint cannot hold a subquery, so the rule for event type lists is a function: only known
-- types, no NULL and no repetition.
CREATE FUNCTION notification_event_types_valid(types TEXT[]) RETURNS BOOLEAN
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT types <@ ARRAY['delay', 'cancellation', 'diversion', 'schedule_change']::TEXT[]
        AND cardinality(types) = (SELECT count(DISTINCT type) FROM unnest(types) AS type)
$$;

-- One row per account that has set preferences. No row means all four event types (TD-003).
CREATE TABLE notification_preferences (
    account_id UUID PRIMARY KEY,
    event_types TEXT[] NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT notification_preferences_event_types_check
        CHECK (notification_event_types_valid(event_types))
);
