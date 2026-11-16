CREATE TABLE IF NOT EXISTS subscriptions (
    subscription_id UUID PRIMARY KEY,
    account_id UUID NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN ('line', 'stop', 'trip')),
    target_id UUID NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT subscriptions_account_target_key UNIQUE (account_id, target_type, target_id)
);

-- Matching looks subscriptions up by target, not by account.
CREATE INDEX IF NOT EXISTS subscriptions_target_idx ON subscriptions (target_type, target_id);

CREATE TABLE IF NOT EXISTS notification_preferences (
    account_id UUID PRIMARY KEY,
    channels JSONB NOT NULL,
    event_categories JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id UUID PRIMARY KEY,
    account_id UUID NOT NULL,
    event_id UUID NOT NULL,
    event_type TEXT NOT NULL,
    category TEXT NOT NULL,
    data JSONB NOT NULL,
    channel TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'delivered', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ NOT NULL,
    last_error TEXT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    delivered_at TIMESTAMPTZ NULL,
    -- FR-NOT-03: at most one notification per passenger, change and channel.
    CONSTRAINT notifications_account_event_channel_key UNIQUE (account_id, event_id, channel)
);

CREATE INDEX IF NOT EXISTS notifications_history_idx
    ON notifications (account_id, created_at DESC);

CREATE INDEX IF NOT EXISTS notifications_due_idx
    ON notifications (next_attempt_at) WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS event_subjects (
    subject_key TEXT PRIMARY KEY,
    last_occurred_at TIMESTAMPTZ NOT NULL
);
