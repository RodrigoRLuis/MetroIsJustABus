# Design

## Context

See proposal.md - Why. The current state that shapes the approach:

- `core/migrations/001_foundation.sql` (outbox), `ticketing/migrations/001_foundation.sql` (`processed_events`,
  `trip_read_model`) and `notification/migrations/001_foundation.sql` exist, but nothing applies them: no runner,
  no entry point, no init mount in `docker-compose.yml`.
- `contracts/openapi/core-v1.yaml` lists `/internal/v1/trips/{trip_id}` without a response schema, and core has no
  route for it. `ticketing/backfill.py` already calls that path (250 ms timeout, 3 attempts).
- `contracts/events/core-event-v1.schema.json` defines the envelope only; `data` is an untyped object.
- `core/messaging.py` binds both consumer queues with routing key `#`, so each consumer receives every event.
- Every core table is private to core (NFR-ARC-04); other components see only the contracts.

## Goals / Non-Goals

**Goals:**

- One schema that every core feature (FEAT-CORE-02 to FEAT-CORE-08) can implement against without reshaping
  tables.
- Contracts complete enough that ticketing, notification and web can build and mock against them now.
- Migrations that run the same way on a laptop, in CI and in every deployed environment.

**Non-Goals:**

- Implementing endpoints other than the trip read endpoints, and implementing trip generation, schedule
  resolution, disruption effects, login or event publishing. Those belong to the features that own them; this
  design fixes the rules they follow.
- Notification channels, passenger contact data and the notification-side event taxonomy (postponed to a team
  issue).
- Audit trail of staff changes (FR-HIS-03), refresh tokens, vehicles or any fleet data (out of scope).

## Decisions

### TD-001: Contract-first scope

Serves: NFR-COM-03, NFR-ARC-04.

This change specifies every core endpoint, event and the token format, creates the full schema, and implements
only `GET /api/v1/trips/{trip_id}` and `GET /api/v1/trips` because ticketing's backfill already depends on them.
Contract tests in this change validate the contract documents and their examples; each feature change adds tests
that its live endpoints match the contract.

- Rejected: implement all endpoints here. It would absorb most of FEAT-CORE-02 to FEAT-CORE-06 into one PR that
  is too large to review, and teammates would wait longer for stable contracts.
- Rejected: contracts and tables per feature only. Ticketing and notification would have nothing stable to build
  against until each core feature lands.

### TD-002: Trips are materialised instances

Serves: FR-OCC-01, FR-DIS-04, FR-NET-07, FR-HIS-01.

`schedule_trips` are templates ("07:15 on Line 3, Mon-Fri"). `trips` are concrete runs with a random UUID, a
`service_day`, a status, a capacity and their own copied stop times in `trip_stop_times`.

- Rejected: templates only, with trip identity computed as `(schedule_trip_id, service_day)`. There would be no
  row to hold capacity, status or delays, the identity would not be a random UUID, and editing a template would
  rewrite past trips (against FR-NET-07).
- Consequence: copying stop times into each trip freezes history, so FR-NET-07 needs no versioned network tables.

### TD-003: Trips are generated when a schedule is published, for its whole window

Serves: FR-NET-03, FR-NET-04, NFR-DAT-03.

Publishing a schedule generates all its trips from `valid_from` to `valid_to`. `valid_to` is required and the
window is at most 90 days (`CHECK (valid_to >= valid_from AND valid_to - valid_from < 90)`). Generation is one
service function, `generate_trips(schedule, from_day, to_day)`, made idempotent by
`UNIQUE (schedule_trip_id, service_day)` on `trips`. Trip generation also applies disruptions already registered
for the new trips' line and window (see TD-008).

- Rejected: a rolling job that keeps the next N days generated. It needs a scheduler inside core (no such
  mechanism exists, and production infrastructure is still open), its tests need simulated days, and whether a
  trip exists would depend on when the job last ran.
- Rejected: a 30-day cap on the schedule window. Staff would have to re-publish monthly, and a schedule could not
  outlive its generated trips.
- Rejected: ticketing inferring trips from schedule events. Ticketing cannot know core's random trip IDs, and the
  priority, DST and reconciliation rules would exist twice.
- **Revisit:** a rolling job may become the better choice when schedules need to be longer or open-ended, when
  trip volume per publish starts to hurt ticketing, or when production has a scheduler anyway. Because the
  generator is idempotent, a job would only add a second caller. Making `valid_to` nullable would be a contract
  change that consumers must coordinate.

### TD-004: Schedule applicability is days of week, window and priority

Serves: FR-NET-04, FR-NET-05, FR-INF-04.

A schedule has `days_of_week` (subset of Mon-Sun), `valid_from`, `valid_to` and an integer `priority`. On each
service day the published schedule of a line with the highest priority applies, and it replaces any lower
schedule for that day; it never adds trips on top. Two published schedules of the same line with the same
priority must not share any day. This is enforced in the database by an exclusion constraint on published
schedules: `line_id WITH =`, `priority WITH =`, `daterange(valid_from, valid_to, '[]') WITH &&`,
`days_of_week WITH &&` (an `int[]`), using the contrib extensions `btree_gist` and `intarray`, which ship with
the `postgres:17-alpine` image.

Publishing reconciles existing future, unstarted trips. Trips of a schedule that loses a day get status
`withdrawn` (not deleted, not `cancelled`), and trips of the winning schedule are generated. When an override is
withdrawn, the earlier trips are reinstated by setting the same rows back to `scheduled`, so `trip_id` values
stay stable for ticketing.

- Rejected: date exception lists (added/removed dates per schedule). A one-day schedule with a higher priority
  expresses the same thing with one concept fewer.
- Rejected: named calendars. They add an entity and screens the demo does not need.
- Rejected: "most recently published wins". The outcome would depend on publish order, and re-publishing a base
  schedule to fix a typo would silently beat a holiday schedule.
- Rejected: forbidding any overlap. Every holiday would require editing the base schedule.

### TD-005: Schedules copy their stop sequence

Serves: FR-NET-02, FR-NET-05, FR-NET-07.

A schedule copies the line's stop sequence into `schedule_stops` when it is created, and its template stop times
reference that copy. Editing `line_stops` affects only schedules created afterwards. Core marks existing
schedules whose sequence no longer matches the line as outdated, and staff replace them with a higher-priority
schedule from a chosen date (TD-004). Deactivating a stop that future trips still serve is rejected with
`422 STOP_IN_USE`. Temporary closures use a diversion (TD-008); permanent ones replace the schedule first.

- Rejected: reject line edits while schedules use the line. Staff could never change a running line.
- Rejected: versioned lines (`line_versions`, effective-dated). It gives the same result with more tables and
  more joins on every read.

### TD-006: Schedule times as local minutes, instants in UTC

Serves: NFR-DAT-03, FR-INF-05, FR-INF-06.

Template and trip stop times store `local_minutes INTEGER CHECK (local_minutes BETWEEN 0 AND 2879)`, which is
minutes after the service day's local midnight. The contract shows them as `"HH:MM"` with `HH` from `00` to `47`.
Postgres `TIME` cannot exceed 24:00, so it is not used. Each trip stop also stores `scheduled_at` and
`expected_at` as `TIMESTAMPTZ`, computed once during generation in `Europe/Lisbon`:

- A local time that does not exist (spring-forward gap) maps to the transition instant.
- A local time that occurs twice (fall-back) maps to its first occurrence.
- Within a trip, `scheduled_at` never decreases from one stop to the next; generation rejects a template that
  would break this.

Both rules keep stops in order, which shifting a non-existent time forward by an hour does not. Readers
(ticketing, next departures, history) compare UTC instants and never redo time-zone arithmetic.

- Rejected: the GTFS "noon minus 12 hours" anchor. It keeps elapsed times exact, but on DST days trips before
  the transition appear an hour off on the wall clock, which is hard to explain to staff.
- Rejected: forbidding stop times between 01:00 and 02:00. It would rule out night buses every day to avoid two
  nights a year, which is stricter than NFR-DAT-03 intends.

### TD-007: Timetable and live trips are separate views

Serves: FR-INF-04, FR-INF-05, FR-INF-06, FR-INF-07.

- `GET /api/v1/lines/{line_id}/timetable?date=` answers "what is planned". It resolves the applicable schedule
  with the same function that trip generation uses (TD-004), returns its template trips in local `"HH:MM"`, and
  lists the disruptions whose declared scope covers that line and date as notices (FR-INF-07). It works for any
  date inside a published schedule's window.
- `GET /api/v1/trips?line_id=&service_day=` and `GET /api/v1/stops/{stop_id}/departures` answer "what is actually
  running", with expected times, cancellations and stops not served.

Rejected: a single view from trips only. Planned timetables would be tied to generated trips, and a passenger
asking "what is planned" would see operational detail instead.

### TD-008: Disruptions keep a declared scope and core applies the effects

Serves: FR-DIS-01 to FR-DIS-07, FR-INF-07, FR-INF-08.

Tables: `disruptions` (type `delay`, `cancellation` or `diversion`; `starts_at`; `ends_at`; passenger-facing
`description`; `resolved_at`; `withdrawn_at`; delay fields `delay_minutes` and `delay_from_sequence`, required
only when the type is `delay`), plus the join tables `disruption_lines (disruption_id, line_id)`,
`disruption_stops (disruption_id, stop_id, alternative_stop_id NULL)` and `disruption_trips (disruption_id,
trip_id)`. Each join table has a composite primary key and foreign keys on both sides.

What the operator enters, and what core fills in:

| Type         | Operator enters                                                      | Core fills in                                                                  |
|--------------|----------------------------------------------------------------------|--------------------------------------------------------------------------------|
| all          | type, description, window                                            | id, status, events                                                             |
| diversion    | lines, stops not served, optional alternative per stop               | `disruption_trips`; `not_served` and `alternative_stop_id` on affected trip stops |
| cancellation | lines and a window, **or** specific trips                            | `disruption_trips`; `disruption_lines` from the trips; `trips.status = cancelled` |
| delay        | one trip, starting stop, minutes (window defaults to the trip's run) | `disruption_lines`, `disruption_trips`; `expected_at` shifted from that stop on |

Effects are applied in both possible orders: registering a disruption applies it to trips that already exist,
and generating trips (TD-003) applies disruptions already registered. Status is derived: `planned` before
`starts_at`, `active` inside the window, `resolved` or `withdrawn` when set by staff. So FR-DIS-07 needs no
scheduler. `scheduled_at` is never changed; only `expected_at`, `not_served`, `alternative_stop_id` and
`trips.status` are.

`POST /api/v1/admin/disruptions/preview` takes the same body as registration, has no side effects and returns
the trips that would be affected. Its contract description says this.

- Rejected: a polymorphic `scope_type` plus `scope_id`. It cannot have a foreign key and cannot hold more than
  one line.
- Rejected: line-wide delays. Delays stay per trip for now.

### TD-009: Capacity is planned on the template trip

Serves: FR-OCC-01.

`schedule_trips.capacity` is required (`CHECK (capacity > 0)`), copied to `trips.capacity` on generation, and
can be overridden per trip by staff, which produces a trip snapshot event. Core does not store occupancy:
ticketing compares validations against this capacity to show occupancy levels.

- Rejected: capacity derived from vehicles. That would be fleet management, which is out of scope.
- Rejected: a per-line default only. Rush-hour and evening trips differ.

### TD-010: Accounts hold no notification contact data

Serves: FR-ACC-01 to FR-ACC-05, NFR-SEC-06.

`accounts (id, email, password_hash, role CHECK IN ('passenger','staff'), display_name, created_at,
deleted_at NULL)`, with a unique index on `lower(email)`. Passwords are stored only as an adaptive hash.

- Staff cannot self-register. The first staff account is created by a deploy-time command whose credentials are
  injected as secrets, never by a migration, because a migration would put the password in git.
- Deletion anonymises the row: personal fields are cleared and `deleted_at` is set, while the `id` stays,
  because other components reference it in their history.
- Contact data and channels are not modelled until the team decides notification channels. Adding columns later
  is a backward-compatible migration.

### TD-011: JWT signed with a key pair (ADR-004)

Serves: NFR-SEC-01, FR-ACC-02, FR-ACC-04, NFR-COM-03.

Core signs tokens with an RS256 private key (`JWT_PRIVATE_KEY`, core only). Ticketing and notification verify
with the public key (`JWT_PUBLIC_KEY`), supplied through environment configuration. The key is not fetched from
core, because notification must never call core.

- Claims: `sub` (account UUID), `role`, `iss = "core"`, `aud = "metroisjustabus"`, `iat`, `exp`. The token
  lives 30 minutes and carries no email or name, because tokens end up in browsers and logs.
- `POST /api/v1/sessions` issues the token. There are no refresh tokens: the passenger logs in again.
- The claims are specified as a JSON Schema in `contracts/`. `.env.example` holds placeholders only; a make
  target generates a local development key pair into the git-ignored `.env`.
- This choice affects every backend, so it is recorded in an ADR.
- Rejected: an HS256 shared secret. Every service holding it could forge staff tokens.
- Rejected: a JWKS endpoint on core. It would need a notification-to-core call, which the architecture forbids.

### TD-012: Events carry snapshots; the event type names the reason

Serves: NFR-COM-03, NFR-REL-02, NFR-REL-06, FR-NET-06, FR-DIS-06.

Each event's `data` holds the full current state of its entity. Catalogue:

| Event types                                                                                              | `data`                                                                   |
|----------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------|
| `core.stop.created`, `.updated`, `.deactivated`                                                          | Stop snapshot                                                            |
| `core.line.created`, `.updated`, `.deactivated`                                                          | Line snapshot including stop sequence                                    |
| `core.schedule.published`, `.withdrawn`                                                                  | Schedule summary (no trips)                                              |
| `core.trip.scheduled`, `.updated`, `.delayed`, `.cancelled`, `.diverted`, `.withdrawn`, `.reinstated`    | Trip snapshot plus optional `cause_disruption_id`                        |
| `core.disruption.registered`, `.updated`, `.resolved`, `.withdrawn`                                      | Disruption plus expanded `line_ids`, `stop_ids`, `trip_ids`              |
| `core.account.deleted`                                                                                   | `{account_id}`                                                           |

- **Trip snapshot:** `trip_id`, `line_id`, `schedule_id`, `service_day`, `status`, `capacity`, `updated_at`, and
  `stops[]` with `sequence`, `stop_id`, `local_time`, `scheduled_at`, `expected_at`, `not_served`,
  `alternative_stop_id`. The same schema is returned by the trip endpoints (TD-014).
- **Ordering:** each trip event's `occurred_at` equals the snapshot's `updated_at`. A consumer replaces its copy
  only when `updated_at` is newer, so duplicates, redeliveries and out-of-order messages are harmless.
- **One change, many trips:** `cause_disruption_id` lets notification treat one disruption and the trip events
  it causes as a single relevant change (FR-NOT-03).
- **Versions:** each event type has its own schema file, versioned through `event_version`. The shared envelope
  stays.
- Rejected: delta events. With at-least-once delivery, redelivery, publisher retries and concurrent commits they
  arrive out of order or twice. Fixing that would need per-trip versions, gap detection and a durable dedupe
  store before applying any delta, and backfill would need a second shape. The size cost of snapshots falls
  only on change events, which are rare; `core.trip.scheduled` would carry the full trip in either design.
- Rejected: batched trip events per line and service day. Not needed at this scale; it remains an option if
  publish volume grows.

### TD-013: Each consumer queue binds only the events it needs

Serves: NFR-PRF-03, NFR-AVL-01.

`ticketing.core-events.v1` binds `core.trip.#`. `notification.core-events.v1` binds `core.disruption.#`, trip
change events (everything under `core.trip.` except `scheduled`), `core.stop.#`, `core.line.#`,
`core.schedule.#` and `core.account.deleted`. The bindings are listed next to each schema in `contracts/events/`
and declared by `core/messaging.py`.

Rejected: keep `#` for both queues. A schedule publish (about 45,000 trip events) would queue ahead of a
disruption in notification's queue and could break the 60-second notification target.

### TD-014: Ticketing backfills from the public trip endpoints

Serves: NFR-COM-05, NFR-ARC-05, FR-INF-05, FR-INF-09.

`GET /api/v1/trips/{trip_id}` returns one Trip snapshot (`404 TRIP_NOT_FOUND`). `GET /api/v1/trips` filters by
`line_id`, `service_day_from` and `service_day_to`, and by `updated_since` so ticketing can catch up after a gap.
It uses cursor pagination. Both endpoints are public, because trip information needs no account. The Trip schema
lists its consumers (`x-consumers: [ticketing, web]`), and ticketing has a consumer contract test that parses a
real response. A breaking change to the schema needs a new API version and the ticketing owner's approval.

- Rejected: separate `/internal/v1/` endpoints. They would break the path convention, need protection against
  outside access (NFR-SEC-05) and duplicate the same data under a second schema.

### TD-015: yoyo-migrations in a separate migrate step (ADR-003)

Serves: NFR-DEP-08, NFR-ARC-04, NFR-DEP-03.

Each backend's migrations are plain SQL files run by `yoyo apply --batch`. yoyo records applied migrations and
locks the database during a run, so concurrent runs are safe. Each migration gets a `NNN_name.rollback.sql`.

- **Migrate step:** `docker-compose.yml` gets `core-migrate`, `ticketing-migrate` and `notification-migrate`.
  Each uses its backend's image with a different command and runs once. Each app depends on its migrate service
  with `condition: service_completed_successfully`, so a failed migration stops the app from starting.
- **Database users:** each database has a migration user with DDL rights (the image's `POSTGRES_USER`,
  `<COMPONENT>_MIGRATION_DATABASE_URL`) and an application user with data rights only (`<COMPONENT>_DATABASE_URL`).
  The application user is created on first start by an init script in the database container, from environment
  variables. Migrations grant privileges and set default privileges for it.
- **Existing files:** the `001_foundation.sql` files are on `main` and are not edited. New migrations do not use
  `IF NOT EXISTS`, because once runs are tracked it would only hide a schema that differs from what the
  migration expects.
- This applies to all backends, so it is recorded in an ADR, with the ticketing and notification owners'
  approval.
- Rejected: our own runner in `platform_common`. We would have to write and test the locking and failure
  handling ourselves.
- Rejected: Alembic. It expects SQLAlchemy; the components use psycopg directly.
- Rejected: migrating at container start. Every replica would migrate, the running app would need DDL rights,
  and a failure would show up as a crash loop instead of a stopped deployment.

### TD-016: Data lifecycle and retention (proposed defaults, confirm in review)

Serves: NFR-DAT-01, FR-HIS-01.

All tables below are owned by core and created in this change.

| Data                                         | Lifecycle                                                       | Retention                                     |
|----------------------------------------------|-----------------------------------------------------------------|-----------------------------------------------|
| accounts                                     | active, then anonymised on deletion                             | row kept, personal fields cleared             |
| stops, lines, line_stops                     | active or deactivated; never deleted                            | kept                                          |
| schedules and templates                      | draft, published, withdrawn; outdated flag                      | kept                                          |
| trips, trip_stop_times                       | scheduled, cancelled, withdrawn; stop times frozen after the run | kept (FR-HIS-01)                              |
| disruptions and scope tables                 | planned, active, resolved or withdrawn                          | kept, including resolved (FR-DIS-02)          |
| outbox_events                                | pending, then published                                         | published rows deleted after 30 days (purge implemented in FEAT-CORE-07) |

### Interactions across components

| Interaction                                  | Mode, and why                                                      | Contract                                     | Timeout / retries                                       | Dependency down                                                        | Duplicates                                                                                | Consistency                                                          |
|----------------------------------------------|--------------------------------------------------------------------|----------------------------------------------|---------------------------------------------------------|------------------------------------------------------------------------|-------------------------------------------------------------------------------------------|----------------------------------------------------------------------|
| ticketing -> core `GET /api/v1/trips[/{id}]` | sync: backfill is needed only on demand (empty copy, gap, unknown trip) | `contracts/openapi/core-v1.yaml`             | 250 ms per attempt, 2 retries (50 ms, 100 ms), as on the validation path | ticketing gets `DependencyUnavailable`; its own spec defines the outcome | GET is idempotent                                                                         | `updated_at` compared with the local copy                            |
| core -> broker -> ticketing, notification    | async: consumers must not depend on core being up, and core must not wait on them | `contracts/events/*.schema.json`             | publisher retries from the outbox until confirmed        | events wait in the outbox or queue and are delivered after recovery    | consumers dedupe on `event_id` and ignore stale `updated_at`                              | outbox row in the same transaction as the state change               |
| token verification in ticketing, notification | no call: local signature check                                     | token claims schema in `contracts/`          | not applicable                                          | not applicable                                                         | not applicable                                                                            | public key from configuration                                        |

## Risks / Trade-offs

- [A schedule publish produces a large burst of trip events (about 45,000 for 10 lines over 90 days)] →
  Notification does not receive `core.trip.scheduled` (TD-013); ticketing absorbs the burst well ahead of the
  trips' service days; outbox retention bounds growth (TD-016).
- [The exclusion constraint depends on the `btree_gist` and `intarray` extensions] → Created in the first
  migration; an integration test proves overlapping schedules with equal priority are rejected. If a production
  database cannot install them, fall back to a check in the service layer under a row lock on the line.
- [Snapshot events are larger than deltas] → Accepted. The extra size applies only to change events, which are
  rare.
- [Contract-first can describe endpoints that turn out wrong once implemented] → Feature changes fix the contract
  first and coordinate with consumers (invariant 12). Only the trip endpoints are relied on before
  implementation, and those are implemented here.
- [Postgres images run init scripts only on an empty volume] → Developers run `make compose-down` with volume
  removal once after this change. Production databases get the application user from deployment configuration.
- [yoyo's PostgreSQL driver selection (psycopg 3 versus psycopg2)] → Pin the yoyo version and the database URL
  scheme in the first task, and prove it with the apply-once integration test.

## Migration Plan

1. Ship the init script, migration users, migrate services and yoyo with the existing `001_foundation.sql`
   files, and verify apply-once on an empty database and on an already-migrated one.
2. Add core migrations `002` onward. They are all additive (new tables, constraints and extensions), so the
   previous core image keeps working against the new schema.
3. Deploy core with the trip endpoints and ticketing with the new backfill path in the same release. The old
   `/internal/v1/` path was never served by core, so nothing that works today breaks.
4. **Rollback:** redeploy the previous images. The additive schema stays compatible with them. If the schema
   itself must be removed in development, run `yoyo rollback` with the per-migration rollback files, or reset
   the volume, since there is no production data yet.
5. After deployment, the pipeline's health and version probes confirm that every backend started, which can
   only happen after its migrate step succeeded.
