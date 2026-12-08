# Review: add-disruption-management

Evidence for each task, recorded during `/opsx:apply` on branch `feat/add-disruption-management` (2026-12-08),
with the project's `.venv`. Exit codes are as observed.

## Task evidence

| Task | Claim | Command | Exit code | Verdict |
|------|-------|---------|-----------|---------|
| 1.1 | The stack is refreshed: `origin/feat/add-network-management` (`de17f8f`) merged into `feat/add-schedules-and-trips` (`ced55c3`, conflicts resolved in three test files), that merged into `feat/add-passenger-consultation` (`04f9b52`, conflicts in `core/network/repository.py`, `service.py`, `tests/test_contracts.py`), and this branch fast-forwarded to it. The #102 event compatibility gate refused #98's removal of `outdated` from `schedule-summary-v1`; on the core owner's decision the schedule events moved to `event_version` 2 on the schedules branch (`9e36d35`, `68b4346`, `5e9c416`; TD-012 of `add-schedules-and-trips`). `limit_lock_wait`, `lock_wait_is_conflict` and `share_lock_stops` exist in `core/network/repository.py` | `grep -n "def limit_lock_wait\|def lock_wait_is_conflict\|def share_lock_stops" core/network/repository.py`; `make test` (478 passed); `make test-integration` (320 passed, 1 skipped) | 0 | PASS |
