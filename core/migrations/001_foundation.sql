CREATE TABLE IF NOT EXISTS outbox_events (
    event_id UUID PRIMARY KEY,
    event_type TEXT NOT NULL,
    event_version INTEGER NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    producer TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    data JSONB NOT NULL,
    published_at TIMESTAMPTZ NULL
);
