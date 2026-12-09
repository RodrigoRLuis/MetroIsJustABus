# Review: add-history-and-audit

Evidence for each task, recorded during `/opsx:apply` on branch `feat/add-history-and-audit` (2026-12-09), with the
project's `.venv`. Exit codes are as observed. Integration runs use their own container names and ports
(`audit-test-*`, ports 57432, 57672, 57673), because other sessions on this machine run their suites at the same
time.

## Task evidence

| Task | Claim | Command | Exit code | Verdict |
|------|-------|---------|-----------|---------|
| 2.1 | `contracts/schemas/audit-entry-v1.schema.json`: the eight fields all required; `occurred_at` a `utc_instant`; `actor_account_id` a uuid or null; `entity_type` the five types and `action` the eight actions, narrowed per type with `if`/`then`; `snapshot` described per type (`stop-v2`, `line-v2`, `schedule-summary-v2` with `trips` for `created`, `trip-v1`, `disruption-v1`); one example per type, the disruption one anonymised; `x-consumers: [web]` | `python -m pytest tests/test_contracts.py` (227 passed), incl. `test_nfr_com_03_contract_examples_validate` for the five examples and `test_fr_his_02_audit_read_staff_only_and_paged`, which also checks that a stop entry with action `published` is invalid | 0 | PASS |
| 2.2 | `core-v1.yaml`: `GET /api/v1/admin/audit-entries` (`listAuditEntries`, FEAT-CORE-08, `x-consumers: [web]`, staff only, `x-implemented: false` until task 5.1) with `from`, `until`, `entity_type`, `entity_id`, `actor_account_id`, `cursor`, `limit` (1 to 500, default 100), the order and cursor of TD-007, and `200 AuditEntryPage`, `400`, `401`, `403`, `503`; `listTrips` gains the optional `stop_id` and the TD-009 rule in its description. Nothing else changed | `python -m pytest tests/test_contracts.py` (227 passed), incl. `test_fr_his_02_audit_read_staff_only_and_paged`, `test_fr_his_02_list_trips_accepts_stop_id`, `test_nfr_sec_01_protected_endpoints_declare_unauthorized_cases` and `test_nfr_com_08_event_compatibility_gate`; `git diff --stat 57626a5 -- contracts/` (78 insertions, no deletion, in `core-v1.yaml`) and `git status --short contracts/` (only the new schema untracked) | 0 | PASS |
