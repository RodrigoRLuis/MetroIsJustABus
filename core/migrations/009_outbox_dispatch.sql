-- The outbox dispatcher of add-event-delivery-retries (TD-002, TD-008) claims the oldest unpublished
-- event, by instant, on every poll. Published rows stay as the record of what core emitted, so the
-- index covers only the pending ones and stays small. Additive: the previous release never reads it.
CREATE INDEX outbox_events_unpublished ON outbox_events (occurred_at, event_id)
    WHERE published_at IS NULL;
