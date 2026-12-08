-- The newest core change consumed for each line, stop, trip, schedule and disruption
-- (add-core-event-consumer, TD-004). The event consumer compares an event's occurred_at with this row to
-- ignore stale changes (NFR-REL-06). It is a consumer watermark, not history, so it is updated in place.
-- Resource ids come from core, so there are no foreign keys (NFR-ARC-04).
CREATE TABLE latest_changes (
    resource_type TEXT NOT NULL,
    resource_id UUID NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    -- The core event that set occurred_at, to trace a decision back to its event.
    event_id UUID NOT NULL,
    CONSTRAINT latest_changes_pkey PRIMARY KEY (resource_type, resource_id),
    CONSTRAINT latest_changes_resource_type_check
        CHECK (resource_type IN ('line', 'stop', 'trip', 'schedule', 'disruption'))
);
