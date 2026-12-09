-- Outbox retention (add-event-publishing TD-004, TD-006). core-worker's outbox-purge task deletes, every hour,
-- the events published more than 7 days ago, oldest first, in batches. This index keeps each batch a range
-- scan over the published rows instead of a full scan of the outbox. Additive: the previous release never
-- reads it, and marking an event published only adds one index entry.
CREATE INDEX outbox_events_published ON outbox_events (published_at)
    WHERE published_at IS NOT NULL;
