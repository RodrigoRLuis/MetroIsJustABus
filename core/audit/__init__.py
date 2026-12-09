"""The audit trail of staff changes (FEAT-CORE-08; FR-HIS-03, FR-HIS-02, NFR-DAT-01).

- log: the writer. Each of the 14 staff commands records one entry through it, on the command's
  connection, so the change, its events and its entry commit together (TD-001, TD-002).
- api, service, repository, model: the staff read GET /api/v1/admin/audit-entries (TD-007), which
  shows the actor as an account id only (TD-008).

Entries are append-only: migration 012 leaves core_app no UPDATE or DELETE on audit_entries except
on actor_account_id, which the anonymisation sets to null two years on (TD-004, TD-006).
"""
