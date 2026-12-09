-- Only the purge reads this index; dropping it removes no row and the previous release ignores it.
DROP INDEX IF EXISTS outbox_events_published;
