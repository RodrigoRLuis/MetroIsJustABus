# Design

## Context

See proposal.md for the motivation. What shapes the approach:

- Every seeded entity has an owner: stops, lines, schedules, trips and accounts belong to core, ticket types to
  ticketing, and subscriptions and preferences to notification. Ticketing and notification learn about trips
  only from core's events, written through its outbox (invariant 6).
- Behind the web container's nginx proxy, `/api/core/`, `/api/ticketing/` and `/api/notification/` reach the
  three backends (`web/nginx.conf`). In production the backends' own ports may not be reachable from outside.
- Stops and lines can only be deactivated, and schedules only withdrawn. Nothing the seed creates can be deleted.
- Core accepts a template departure from 00:00 to 23:59 only. Stop times after midnight come from the line's
  travel times (`DepartureTime`, `LineStops` in `contracts/openapi/core-v1.yaml`). A schedule window is at
  most 90 days. Publication generates trips from now to `valid_to`, and #100 measured 3.9 s for 5,400 trips.
- Ticketing's `POST /api/v1/admin/ticket-types` requires an `Idempotency-Key`. Core's create calls take
  none.
- Staff accounts cannot register. The first one exists in every environment through
  `core.accounts.bootstrap_staff`, with `STAFF_BOOTSTRAP_EMAIL` and `STAFF_BOOTSTRAP_PASSWORD`.

## Goals / Non-Goals

**Goals:**

- One command gives the same demo data in every environment. A second run changes nothing (NFR-DEP-03).
- No secret is committed, passed as an argument or printed (NFR-SEC-02).
- `disrupt.py` (#149) reuses the configuration, the HTTP client and the staff sign-in.

**Non-Goals:**

- Return directions. Each line runs one way, which is enough for the demo.
- Public holidays and schedule exceptions. 2026-12-25 and 2027-01-01 get the weekday schedule.
- Successor schedules after the 30-day window (see Risks).
- Tickets, validations or occupancy data. The demo creates them live through the web app.
- Generating load. `make test-performance` keeps its own SQL volume for local measurement only.

## Seed data

The seed defines the data as one constant in `seed.py` (TD-011). Names are fictional. The interchanges are
`Central Square` (lines 10, 20, 40), `Riverside Station` (10, 30) and `Market Hall` (20, 30). The four lines
have 22 stops between them, and a few are placed next to a stop of another line, so that #149 can name them
as a diversion's alternative.

| Line | Stops | Travel | Capacity | Monday-Friday | Saturday-Sunday | Shows |
|---|---|---|---|---|---|---|
| `10` | 7 | 28 min | 60 | every 10 min, 06:00-23:50 | every 15 min, 07:00-23:45 | frequent service, followed by the demo passenger |
| `20` | 8 | 44 min | 60 | every 15 min, 06:00-23:45 | every 20 min, 07:00-23:40 | trips past midnight, last arrival about 24:29 (NFR-DAT-03) |
| `30` | 5 | 16 min | 10 | every 15 min, 07:00-23:45 | every 20 min, 07:00-23:40 | occupancy fills quickly (FR-OCC-05) |
| `40` | 6 | 40 min | 60 | every 15 min, 06:00-23:45, and every 30 min, 00:00-05:30 | the same | a trip under way at any hour (#131); last arrival about 24:25 |

- Each line has two schedules, `Demo weekdays` (days 1-5) and `Demo weekends` (days 6-7). Both have priority
  0. They share no day, so publishing them cannot answer `SCHEDULE_CONFLICT`.
- Each schedule has `valid_from` = the run's service day in Europe/Lisbon and `valid_to` = 29 days later, so
  the window is 30 days (TD-002). That gives about 9,000 trips. The largest schedule, line 10 on weekdays, has
  about 2,400.
- Ticket types are in EUR and valid on all lines:

  | Name | Price (cents) | Validity | Journeys |
  |---|---|---|---|
  | Single journey | 160 | 90 min | 1 |
  | 10 journeys | 1400 | 30 days | 10 |
  | 24-hour pass | 650 | 1,440 min | 50 |

  The pass needs a journey count because `permitted_journeys` is a required integer of at least 1.
  Its conditions text says 50 journeys, more than any demo uses.
- The demo passenger, display name `Demo Passenger`, follows line `10` and stop `Market Hall`. Line 10 does not
  serve Market Hall, so a disruption on line 20 or 30 at that stop reaches the passenger through the stop
  (FR-NOT-01). The preferences are set to all four event types, so every disruption type (delay,
  cancellation, diversion) and schedule changes are on. Time windows are left alone: a new passenger has none,
  which means no restriction.

## Decisions

### TD-001 REST APIs only, through the web proxy

NFR-DEP-03, invariant 10. The seed calls the public versioned APIs at one `DEMO_BASE_URL`, the web container's
address, under `/api/core`, `/api/ticketing` and `/api/notification`. So every write passes each owner's
validation and core's outbox, and ticketing and notification receive the trips as events like any other.
The seed is an external client, like a browser running the web app. It adds no path between components, so
it needs no ADR.

Alternatives: three backend URLs would mean three variables per environment, and the backends may not be
reachable in production. Inserts into the databases would break invariant 10 and skip the outbox, so
ticketing would never learn the trips and notification would never match them.

### TD-002 A 30-day schedule window

NFR-DEP-03. A 30-day window covers the final delivery and the grading weeks, and it generates about 9,000
trips in one run.

Alternatives: 90 days, the maximum, would generate 29,000-36,000 trips and events in one go. 7 days would
expire about 2026-12-17. A re-run would then need successor schedules, because #100 cannot extend a schedule
past its `valid_to`. Once #100 limits publication to its rolling horizon, the same schedules generate fewer
trips at once, and the seed does not change.

### TD-003 Look up existing data before each create

NFR-DEP-03. The seed matches active entities only. Deactivated stops, lines and ticket types are history, so a
re-run after recovery creates new ones.

| Entity | Found by | When found |
|---|---|---|
| Stop | name, in `GET /api/v1/admin/stops?status=active` | reused |
| Line | code in `GET /api/v1/admin/lines`, ignoring letter case. `409 LINE_CODE_TAKEN` on create also means it exists | reused if active (TD-006); a deactivated line keeps its code taken, so the run stops with an error naming it |
| Schedule | name within its line, in `GET /api/v1/admin/schedules?line_id=` | draft: published. Published: skipped, with a warning if `valid_to` is past. Withdrawn: warning, not recreated |
| Ticket type | name, among active types in `GET /api/v1/admin/ticket-types` | reused |
| Passenger | `409 EMAIL_ALREADY_REGISTERED` on `POST /api/v1/accounts` | signs in with the configured password |
| Subscription | `(target_type, target_id)` in `GET /api/v1/subscriptions`, which lists paused ones too. `409` on create still means it exists | active: kept. Paused: warning, not resumed (as TD-006 for lines), because a paused one also answers `409` |
| Preferences | always `PUT`, which is idempotent | replaced |

Each ticket type create sends a fresh random `Idempotency-Key`, because ticketing requires one. The lookup by
name, not the key, is what prevents a duplicate.

Alternative: fixed `Idempotency-Key`s for every create. Not every create call accepts one: core's stop, line
and schedule creates do not.

### TD-004 Trips past midnight come from travel time

NFR-DAT-03, NFR-DEP-03. Lines 20 and 40 have 44 and 40 minutes of travel, so their 23:45 departures arrive
about 24:29 and 24:25. Line 40 also has template departures from 00:00 to 05:30 every 30 minutes, which
belong to their own service day. With 40 minutes of travel and a departure at least every 30 minutes, a
line-40 trip is under way at any hour.

Alternative: a `24:30` departure. Core rejects it, because a departure must be between 00:00 and 23:59.

### TD-005 No disruptions, and a shared module for #149

NFR-DEP-03. The seed registers no disruption. #149 owns them. The seed provides the named lines, the
interchanges and the stops that can serve as alternatives, plus `infra/demo/client.py`:

- `load_config(environ, *, passenger)` reads `DEMO_BASE_URL` and `STAFF_BOOTSTRAP_*`, and also
  `DEMO_PASSENGER_*` when `passenger` is true. It returns a configuration or raises an error naming the
  missing variable (TD-009).
- `ApiClient(base_url, correlation_id)` has `get`, `post` and `put`, which take a backend (`core`,
  `ticketing` or `notification`), a path, an optional JSON body, a token, an optional `Idempotency-Key` and a
  timeout. They return the decoded JSON or raise `ApiError(method, path, status, code, correlation_id)`
  (TD-010).
- `sign_in(client, email, password)` returns an access token, and `sign_in_staff(client, config)` signs in
  with the staff credentials.

Alternative: seeding disruptions too. A disruption registered at seed time would be over before graders see
it.

### TD-006 A line that differs is reported, not patched

NFR-DEP-03. When a line with the seed's code exists but its stop sequence or travel times differ from the
seed's data, the seed prints a warning and leaves the line unchanged. It then reconciles the line's schedules
as usual.

Alternative: patching the line back to the seed's data would overwrite edits that staff make during a demo.

### TD-007 `--dry-run` prints the plan

NFR-DEP-03. With `--dry-run`, the seed signs in and runs every lookup of TD-003. It then prints what it would
create, publish, skip or warn about, and sends no create, publish or `PUT`. When the passenger does not exist
yet, the plan says the account and its subscriptions will be created. The production run is preceded by a dry
run, because seeded stops and lines can only be deactivated, never deleted.

Alternative: a run against a staging copy of production. There is no staging environment, and the CI
development stack is thrown away after each job (ADR-008).

### TD-008 Python with the standard library

NFR-DEP-03. The seed is a Python module run from the repository root as
`python -m infra.demo.seed`. It uses `urllib.request`, `json`, `uuid` and `zoneinfo`, and needs no new
dependency. `disrupt.py` imports `infra.demo.client` the same way.

Alternative: reusing #160's TypeScript helpers. They are tied to Playwright and built for unique data per run,
not for finding existing data.

### TD-009 Configuration and secrets from the environment

NFR-SEC-02, NFR-DEP-05. The scripts read only environment variables. `make demo-seed` first loads the file named
by `DEMO_ENV_FILE` (default `.env`) with `set -a`, as the README's staff bootstrap does, so production
credentials can stay in a git-ignored file outside the repository. Staff sign in with the existing
`STAFF_BOOTSTRAP_EMAIL` and `STAFF_BOOTSTRAP_PASSWORD`, which every environment already has. The seed refuses
a password that starts with `replace-with-`, the placeholder prefix of `.env.example`, so a public placeholder
never becomes a real password in production. It never prints a password or a token, and it takes no secret as
a command-line argument, which would end up in shell history.

Alternatives: separate `DEMO_STAFF_*` variables would copy the same secret into a second place per
environment. Password flags would leave the password in shell history and `ps` output.

### TD-010 Timeouts, no retries, stop on the first error

NFR-COM-05, invariants 11 and 13. Each request has a timeout of 10 s. Schedule publication has 60 s,
which matches nginx's default `proxy_read_timeout`, so a longer wait would only end in the proxy's 504.
Every request of a run carries the same `X-Correlation-Id`, which the seed prints when it starts.

On any error the seed stops and prints the method, the path, the status, `error.code` and the
`correlation_id`. It exits with 1, or with 2 for a configuration error. A timeout, a refused connection or a
response without an error body (such as the proxy's 502 or 504) is reported with the run's own correlation
id. A run that stops partway leaves only completed, valid entities. A re-run finds them (TD-003) and continues.

The seed does not retry. This is a recorded exception to invariant 11 and to the retry part of NFR-COM-05,
scoped to `infra/demo/`. The team
decided it on 2026-12-10 when this change was planned. The seed is a one-off command that an operator watches,
and the safe re-run is its retry. Retrying would add code and tests a day before delivery and gain nothing the
operator can't do. #149 decides its own behaviour for `--every`, which moves on to the next attempt after an
error.

Alternative: up to two retries with backoff (1 s, 2 s) for `GET`, `PUT`, any 503 and creates that carry an
`Idempotency-Key`, which would meet invariant 11 and NFR-COM-05 literally. The team rejected it for the reasons above.

### TD-011 Desired state as data, reconciled against reads

NFR-DEP-03, invariant 14. `build_plan(service_day)` turns the data constant into the desired entities, with the
day injected. `reconcile(client, plan, dry_run)` compares them with the lookups and performs the writes. Only
`main` reads the clock and the environment. Unit tests drive `reconcile` with a fake client that serves lookups
from memory and records writes. So they need no running stack, no clock and no sleeping.

Alternative: a linear script of create calls. It could not offer `--dry-run`, and it could be tested only
against a running stack.

## Cross-component interactions

| From -> to | Calls | Mode |
|---|---|---|
| seed -> core | `POST /api/v1/sessions`, `POST /api/v1/accounts`, `GET`/`POST /api/v1/admin/stops`, `GET`/`POST /api/v1/admin/lines`, `GET`/`POST /api/v1/admin/schedules`, `POST /api/v1/admin/schedules/{id}/publication` | synchronous REST, `contracts/openapi/core-v1.yaml` |
| seed -> ticketing | `GET`/`POST /api/v1/admin/ticket-types` | synchronous REST, `contracts/openapi/ticketing-v1.yaml` |
| seed -> notification | `GET`/`POST /api/v1/subscriptions`, `PUT /api/v1/notification-preferences` | synchronous REST, `contracts/openapi/notification-v1.yaml` |

- **Synchronous** (NFR-COM-04): the seed is a command-line tool that needs each answer before the next step.
  Lines need stop ids, schedules need line ids and subscriptions need the passenger's token.
- **Timeout and retries**: 10 s, 60 s for publication, no retries (TD-010).
- **Dependency down** (NFR-COM-05): a 503, or the proxy's 502 or 504, stops the run with exit code 1. Nothing
  else is affected, because the seed is not part of any component.
- **Duplicates** (NFR-COM-06): TD-003. A timed-out create that the owner committed anyway is found by the next
  run's lookup.
- **Consistency** (NFR-COM-07): there is no operation across components. Each create commits in its owner on its
  own. Trips reach ticketing and notification through core's outbox, eventually. Subscriptions name core ids,
  which notification does not check (TD-005 of `add-subscriptions-and-preferences`).

## Data

No component gets a new table, column or migration, so compatibility with the previous release is unaffected.
The seeded rows are ordinary data of their owners, with the lifecycle and retention those owners already
define (`docs/data-retention.md`, NFR-DAT-01). The schedules stop generating trips when their window ends. Past
trips stay as history (invariant 9).

## Rollout and recovery

1. Local: on a fresh `make compose-up`, after `make dev-keys` and the staff bootstrap, set the `DEMO_*` values in
   `.env`. Then run `make demo-seed ARGS=--dry-run`, and `make demo-seed` twice. The second run creates nothing.
2. Production, after the merge is deployed: add `DEMO_BASE_URL` and `DEMO_PASSENGER_*` to the VM's
   `/opt/metroisjustabus/.env`, which already holds the production `STAFF_BOOTSTRAP_*`. From the deploy
   checkout `/opt/metroisjustabus`, which then holds the seed, run `make demo-seed ARGS=--dry-run` and review
   the plan. Then run it without `--dry-run`. Record the output, which contains no secret, the checkout's
   commit and the commit from `GET /version` as evidence. The team decided on 2026-12-10 that the run waits for
   the merge rather than using a separate checkout, so there is one procedure, the README's.
3. Recovery: the seeded data is ordinary data owned by each backend, so staff remove it through the same APIs.
   They withdraw the schedules, deactivate the lines and stops, and deactivate the ticket types (`PUT` with
   `active: false`). The demo passenger can delete their own account. Nothing is hard-deleted. There is no
   code to roll back in any component. Reverting this change removes only the scripts.

## Risks / Trade-offs

- [Seeded production data cannot be deleted] → dry run first (TD-007). The data is fictional and harmless, and
  recovery deactivates it.
- [About 9,000 `core.trip.scheduled` events at once in production] → the schedules are published one after
  another, not in parallel. Each publication is an ordinary staff action in the range #100 measured. Creations
  notify nobody. #141 alerts when a queue holds more than 1,000 ready messages for 10 minutes. The operator
  watches the broker dashboard during the run, and a firing alert means a consumer is falling behind
  (`docs/broker-operations.md`).
- [A transient error stops the run] → the operator re-runs it (TD-010). The run takes about a minute, and the
  30-minute staff token does not expire within it.
- [Two seed runs at the same time] → stop names are not unique, so concurrent runs could create duplicate stops.
  Line codes stay unique, and a second publication of the same days answers `SCHEDULE_CONFLICT`. The README
  says to run one seed at a time.
- [The window ends 2027-01-08] → after that, a re-run warns that the published schedules are past and creates no
  trips. Staff publish successor schedules through the API, and #100's rolling generation removes the limit.
- [A staff stop or ticket type with a seed name is reused] → intended. The names are fictional, so this
  happens only with data the seed created itself.
- [No daylight-saving change falls in the window] → the past-midnight behaviour still shows. Core's own tests
  cover daylight-saving changes (NFR-DAT-03).
