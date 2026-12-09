# Data Retention: Core

NFR-DAT-01 asks for a lifecycle and retention policy for every type of data. This document gives core's, one row per
type of data it stores (TD-008 of `add-event-publishing`). Other components document their own data; ticketing's is
in [ticketing.md](ticketing.md), notification's in [notification.md](notification.md).

Every table that core's migrations create appears below; `tests/test_data_retention.py` fails when a new one does
not. Times are elapsed time from UTC instants, never Lisbon calendar days.

| Data (tables) | What ends its active life | Kept after that | What happens at the end | What enforces it | Why |
|---|---|---|---|---|---|
| Outbox, pending (`outbox_events` with `published_at` NULL) | The broker confirms the event and the `outbox-relay` task of `core-worker` sets `published_at` | Until it is published, however long | Never deleted | The purge deletes only `published_at < cutoff`, which a NULL never meets (`Outbox.purge_published`) | A committed change never loses its event (invariant 6, NFR-REL-02) |
| Outbox, published (`outbox_events` with `published_at` set) | `published_at` | 7 days | Deleted by the `outbox-purge` task of `core-worker`, every hour, in batches of 500, each its own transaction | `core/outbox_purge.py`; index `outbox_events_published` (migration 011) | A delivery buffer, not history: FR-HIS-01's history is in the domain tables and each consumer keeps its own copy. A week covers a weekend plus noticing a delivery incident and inspecting the dead-letter queues (TD-004) |
| Stops and lines (`stops`, `lines`) | Deactivation (`status = 'deactivated'`) | Indefinitely | Nothing: a deactivated stop or line stays readable | Core has no delete path for them; the status checks of migration 004 | Past trips, schedules, disruptions, tickets and validations refer to them (FR-NET-07, FR-HIS-01) |
| A line's stop list (`line_stops`) | The next edit of the line's stops | Not kept | Deleted and written again in the edit's transaction (`NetworkRepository.replace_line_stops`) | The line edit's transaction | Only the current list is needed: what each trip served is kept in its own `trip_stop_times` (FR-NET-07, FR-HIS-01) |
| Schedules (`schedules`, `schedule_trips`) | Withdrawal (`status = 'withdrawn'`), or the end of the validity window | Indefinitely | Nothing | Core has no delete path for them | Generated trips refer to their schedule and template trip (FR-HIS-01) |
| Trips (`trips`) | Its last stop passes, or it is cancelled or withdrawn | Indefinitely | Nothing: a past trip reads as it ran | Core has no delete path for trips; the status check of migration 006 | History is never silently overwritten (invariant 9, FR-HIS-01); ticketing's journeys and validations refer to `trip_id` |
| Trip stop times (`trip_stop_times`) | Each stop's row is fixed once that stop has passed | Indefinitely | Nothing | Before a trip starts, line edits and disruptions rewrite its rows (`replace_stop_times`); the planner never changes a stop that has passed or a finished trip (TD-003 of `add-disruption-management`) | A past trip reads as it ran (FR-HIS-01, FR-NET-07) |
| Retired schedule tables (`schedule_stops`, `schedule_trip_stop_times`) | Retired by migration `009_schedule_departures`: no longer written or read | Until a later release drops them | Dropped by a later migration | Migrations remove only in a release after the one that stops using a table (project rule) | Compatibility with the previous release (NFR-DEP-08) |
| Disruptions (`disruptions`, `disruption_lines`, `disruption_stops`, `disruption_trips`) | Resolution (`resolved_at`), withdrawal (`withdrawn_at`) or the end of its window | Indefinitely, with the registration's `idempotency_key` and `request_hash` | Nothing: a resolved disruption stays a timetable notice | Core has no delete path; join rows are added, never removed | FR-HIS-01, FR-DIS-02 |
| Accounts (`accounts`) | A passenger deletes the account. Staff accounts have no deletion path in core yet | The row, anonymised at once: email, password hash and display name are cleared; id, role and `deleted_at` stay | Anonymised, never deleted | `AccountService.delete_own` and the `accounts_deleted_is_anonymised_check` constraint | FR-ACC-05: the personal data goes, and the id stays, so the history kept by ticketing and notification stays consistent |
| Audit entries (`audit_entries`) | The staff command that writes the entry; an entry is never changed after that | The change (entity, action, snapshot, `correlation_id`, `occurred_at`) indefinitely; the actor (`actor_account_id`) for 2 calendar years after `occurred_at` | `actor_account_id` set to `null` by the `audit-anonymise` task of `core-worker`, every 24 h, in batches of 500, each its own transaction; the entry is never deleted | `core/audit/anonymise.py`; migration 012 leaves core's application role no `UPDATE` or `DELETE` on the table except on `actor_account_id` | FR-HIS-01 and FR-HIS-03 need the change kept; the actor links to a staff account's email, so it is personal data kept no longer than needed to answer "who did this?" (TD-006 of `add-history-and-audit`, NFR-DAT-01, NFR-SEC-06) |

## Outbox purge in operation

The purge runs inside `core-worker` next to the relay, and never stops it: a failing purge is retried on its own
backoff (ADR-013). Each run logs one `INFO` line with the number of events deleted. A run that meets an unavailable
database or a statement timeout deletes nothing more: every batch already committed stays deleted, and the next run
continues. How to inspect the worker is described in [broker-topology.md](broker-topology.md#core-worker-and-outbox-relay).
