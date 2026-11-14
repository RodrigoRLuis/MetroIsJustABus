CREATE TABLE IF NOT EXISTS processed_events (
    event_id UUID PRIMARY KEY,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS trip_read_model (
    trip_id UUID PRIMARY KEY,
    payload JSONB NOT NULL,
    source_occurred_at TIMESTAMPTZ NOT NULL
);
