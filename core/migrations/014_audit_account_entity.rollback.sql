-- Restoring the five-value check would fail on an account entry, and deleting entries would break the
-- append-only audit trail (TD-004 of add-history-and-audit). Refuse while any exists; the recovery path
-- keeps 014 applied, which the previous release tolerates (design, Migration Plan of
-- add-staff-account-creation).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM audit_entries WHERE entity_type = 'account') THEN
        RAISE EXCEPTION 'audit_entries holds account entries: 014_audit_account_entity is not rolled back';
    END IF;
END
$$;

ALTER TABLE audit_entries
    DROP CONSTRAINT audit_entries_entity_type_check,
    ADD CONSTRAINT audit_entries_entity_type_check
        CHECK (entity_type IN ('stop', 'line', 'schedule', 'trip', 'disruption'));
