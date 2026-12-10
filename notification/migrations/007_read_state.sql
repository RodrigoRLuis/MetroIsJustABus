-- The passenger's read state of each notification (add-notification-read-state, TD-001, TD-002, TD-006).
-- read_at is null while the notification is unread, and is the instant the passenger marked it read.

ALTER TABLE notifications ADD COLUMN read_at TIMESTAMPTZ NULL;

-- A notification is read after it is delivered: marks use the database clock that decides visibility.
ALTER TABLE notifications ADD CONSTRAINT notifications_read_after_delivery
    CHECK (read_at IS NULL OR read_at >= delivered_at);

-- History stays append-only for its content (add-notification-history TD-004): 004 revoked UPDATE on the
-- table, and the application may now update this one column and no other.
GRANT UPDATE (read_at) ON notifications TO notification_app;

-- Notifications the passenger could already see start read, so nobody gets a badge for their whole history.
-- read_at is this migration's time, not a read the passenger made. A notification still held for a time
-- window has a future delivered_at and stays unread (TD-002).
UPDATE notifications SET read_at = now() WHERE delivered_at <= now();

-- The unread count and "read up to" scan only the passenger's unread rows (TD-006).
CREATE INDEX notifications_account_unread_idx
    ON notifications (account_id, delivered_at) WHERE read_at IS NULL;
