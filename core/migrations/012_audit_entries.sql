-- The audit trail of staff changes (add-history-and-audit). Additive: the previous release never reads or
-- writes the table, so rolling back only the image just stops new entries.

-- TD-003: one row per committed staff command, holding the snapshot the response returned. No foreign key on
-- actor_account_id: an entry outlives the account, and the anonymisation sets it to null (TD-006).
CREATE TABLE audit_entries (
    audit_entry_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    occurred_at TIMESTAMPTZ NOT NULL,
    actor_account_id UUID NULL,
    entity_type TEXT NOT NULL,
    entity_id UUID NOT NULL,
    action TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    snapshot JSONB NOT NULL,
    CONSTRAINT audit_entries_entity_type_check
        CHECK (entity_type IN ('stop', 'line', 'schedule', 'trip', 'disruption')),
    CONSTRAINT audit_entries_action_check CHECK (action IN (
        'created', 'updated', 'deactivated', 'published', 'withdrawn', 'capacity_overridden',
        'registered', 'resolved'
    ))
);

-- The unfiltered read, the time-range filters and the anonymisation; then the history of one entity.
CREATE INDEX audit_entries_occurred_at_idx ON audit_entries (occurred_at);
CREATE INDEX audit_entries_entity_idx ON audit_entries (entity_type, entity_id, occurred_at);

-- TD-004: append-only for the application. The default privileges of 002 granted UPDATE and DELETE; only the
-- actor column may still change, which the anonymisation needs. core_app never had TRUNCATE.
REVOKE UPDATE, DELETE ON audit_entries FROM core_app;
GRANT UPDATE (actor_account_id) ON audit_entries TO core_app;
