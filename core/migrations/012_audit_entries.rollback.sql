-- Drops the audit trail with every entry in it. Export it first with `pg_dump --table=audit_entries` as the
-- owner role (design.md, Rollback); redeploying the previous image without this rollback keeps the entries.
DROP TABLE audit_entries;
