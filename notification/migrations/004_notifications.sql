-- Delivered notifications, kept as each passenger's history (add-notification-history, TD-001 to TD-007).
-- Under ADR-007 a notification is delivered when this row exists. The account id comes from core and the
-- snapshot is core's published data, so there are no foreign keys (NFR-ARC-04).
CREATE TABLE notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id UUID NOT NULL,
    -- The core event that caused the notification.
    event_id UUID NOT NULL,
    event_type TEXT NOT NULL,
    change_type TEXT NOT NULL,
    -- The core event's event_version: the version of the data schema the snapshot follows (TD-010).
    event_version SMALLINT NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    delivered_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    snapshot JSONB NOT NULL,
    CONSTRAINT notifications_event_type_check
        CHECK (event_type IN ('delay', 'cancellation', 'diversion', 'schedule_change')),
    -- The core event types that map to an event type of interest (TD-003).
    CONSTRAINT notifications_change_type_check CHECK (change_type IN (
        'core.trip.delayed', 'core.trip.cancelled', 'core.trip.reinstated', 'core.trip.diverted',
        'core.trip.updated', 'core.trip.withdrawn',
        'core.disruption.registered', 'core.disruption.updated', 'core.disruption.resolved',
        'core.disruption.withdrawn',
        'core.schedule.published', 'core.schedule.withdrawn',
        'core.line.updated', 'core.line.deactivated',
        'core.stop.updated', 'core.stop.deactivated'
    )),
    CONSTRAINT notifications_event_version_check CHECK (event_version >= 1),
    CONSTRAINT notifications_snapshot_check CHECK (jsonb_typeof(snapshot) = 'object'),
    -- At most one notification per account and core event, also when the event is redelivered (FR-NOT-03).
    CONSTRAINT notifications_account_event_key UNIQUE (account_id, event_id)
);

-- The history list: one account's notifications, newest first, read with a keyset cursor (TD-007).
CREATE INDEX notifications_account_delivered_idx
    ON notifications (account_id, delivered_at DESC, id DESC);

-- History is append-only (TD-004): the application inserts (#44), reads, and deletes with the account
-- (ADR-007, #42), but never rewrites a delivered notification.
REVOKE UPDATE ON notifications FROM notification_app;
