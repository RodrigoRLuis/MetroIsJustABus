REVOKE UPDATE (read_at) ON notifications FROM notification_app;
DROP INDEX notifications_account_unread_idx;
-- Dropping the column drops notifications_read_after_delivery with it, and the read state is lost.
ALTER TABLE notifications DROP COLUMN read_at;
