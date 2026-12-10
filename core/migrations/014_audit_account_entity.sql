-- depends: 012_audit_entries
-- Staff account creation is audited (add-staff-account-creation TD-005, TD-006). Adds account to the entity
-- types; the action check already holds created. Additive: the previous release never writes account, so it
-- runs unchanged against this schema. Numbered 014 because 013 is planned by add-rolling-trip-generation.
-- The dependency makes a rollback of 012 roll back 014 first, which yoyo otherwise leaves marked applied.
ALTER TABLE audit_entries
    DROP CONSTRAINT audit_entries_entity_type_check,
    ADD CONSTRAINT audit_entries_entity_type_check
        CHECK (entity_type IN ('stop', 'line', 'schedule', 'trip', 'disruption', 'account'));
