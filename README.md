# MetroIsJustABus

Automated Software Engineering Course Project 2026/2027.

## Platform foundation

The foundation contains four independently buildable application components:

- `web`: React/TypeScript passenger and staff application shell.
- `core`: Flask service for core-owned network and account data.
- `ticketing`: Flask service for ticketing-owned data and the core trip read model.
- `notification`: Flask API/worker boundary for notification-owned data.

Core, ticketing, and notification each own a separate PostgreSQL database. Core publishes durable
events through RabbitMQ; ticketing and notification consume their own queues. The only synchronous
backend-to-backend path is ticketing's bounded trip backfill request to core.

## Local development

The checked-in `.env.example` contains development-only values and placeholders, and must not be
used for production secrets. Core refuses to start with its placeholder signing key, and the broker
refuses its placeholder passwords, so create a git-ignored `.env` with a local RS256 key pair and
broker passwords first (ADR-005, ADR-016):

```text
make dev-keys
```

`make dev-keys` creates `.env` from `.env.example` only when it is missing. It replaces the key pair
on every run, and writes each broker password (`RABBITMQ_PASSWORD` and the four
`RABBITMQ_*_PASSWORD` client passwords) only when it is missing, empty or still a placeholder, so run
it again after pulling this change and an existing `.env` gains the new broker lines without changing
the others. When `.env.example` gains another variable, copy the new line into your `.env`; docker
compose names any variable that is still missing.

Start the complete local topology:

```text
docker compose --env-file .env up --build
```

Check `http://localhost:8000/health`, `http://localhost:8001/health`, and
`http://localhost:8002/health`. Each service also exposes `/version`.

Run the foundation tests and checks:

```text
EVENT_CONTRACT_BASE_REF=$(git merge-base origin/main HEAD) python -m pytest
python -m ruff check shared core ticketing notification tests
docker compose --env-file .env.example config
```

Note: Plain `python -m pytest` also works locally without setting `EVENT_CONTRACT_BASE_REF`, as it automatically defaults to the `git merge-base` with `origin/main` (or `main`). In CI (`CI=true`), `EVENT_CONTRACT_BASE_REF` is required.

To discard local database and broker state, stop the topology and remove its named volumes:

```text
docker compose --env-file .env down -v
```

Migrations in each backend's `migrations/` directory are additive and must not be edited after
they reach `main`. Feature changes must add their contracts under `contracts/` before implementing
the corresponding producer or consumer.

## Running migrations

Each backend's migrations are plain SQL files in `<component>/migrations/`, applied by
[yoyo-migrations](https://ollycope.com/software/yoyo/latest/) (ADR-004). Every `NNN_name.sql` has a
`NNN_name.rollback.sql`. The topology runs them in one-off services before the backends start:
`core-migrate`, `ticketing-migrate` and `notification-migrate` connect with the migration user
(`<COMPONENT>_MIGRATION_DATABASE_URL`), apply what is missing and exit. A backend starts only after its
migrate service exited with code 0, and then connects with its application user
(`<COMPONENT>_DATABASE_URL`), which can read and write data but cannot change the schema.

The database containers create the application users on the first start of an empty volume. After
pulling this change, reset your development volumes once:

```text
docker compose --env-file .env down -v
docker compose --env-file .env up --build -d
```

Check that every migrate service exited with code 0:

```text
docker compose --env-file .env ps -a core-migrate ticketing-migrate notification-migrate
docker compose --env-file .env logs core-migrate
```

Re-run the migrations of one backend, for example after adding a migration file:

```text
docker compose --env-file .env run --rm core-migrate
```

A new migration gets the next number and a rollback file, and must stay compatible with the previous
release (add first, remove in a later release). Do not use `IF NOT EXISTS` in new migrations.

Run the integration tests, which start throwaway PostgreSQL 17 and RabbitMQ 4 containers and remove
them afterwards:

```text
make test-integration
```

`make test` runs everything except the integration tests. Integration tests are skipped when
`TEST_POSTGRES_URL` or `TEST_RABBITMQ_URL` is missing, and fail instead when `CI=true`.

System tests stop and restart the containers of a running stack to check that the event path
recovers from broker and consumer failures and that consultation, purchase and validation work while
the broker is down. They are skipped unless `SYSTEM_TEST_COMPOSE` names a disposable stack, so
`make test` reports them as skipped. CI runs them on every development deployment. Locally, with
ports 8080, 8000-8002 and 3000 free, `make test-system` starts a throwaway stack, runs them and
removes it (`docs/broker-topology.md`, "Run failure and recovery tests").

```text
make test-system
```

## Accounts and access tokens

Core registers passengers, logs them in and issues RS256 access tokens that live 30 minutes
(ADR-005). Core signs with `JWT_PRIVATE_KEY`; ticketing and notification verify with
`JWT_PUBLIC_KEY` through `platform_common.auth`. Core checks its key at startup and exits with an
error naming `JWT_PRIVATE_KEY`, without printing the value, when it is missing or not an RSA private
key of at least 2048 bits. Both a multi-line PEM and the one-line `\n`-escaped form that
`make dev-keys` writes are accepted.

### First staff account

Registration only creates passengers. Create the first staff account once per environment with the
email and password in `STAFF_BOOTSTRAP_EMAIL` and `STAFF_BOOTSTRAP_PASSWORD` (set them in `.env`;
never pass them as arguments, which end up in shell history):

```text
set -a; . ./.env; set +a
docker compose --env-file .env run --rm -e STAFF_BOOTSTRAP_EMAIL -e STAFF_BOOTSTRAP_PASSWORD \
  core python -m core.accounts.bootstrap_staff
```

Running it again changes nothing. It fails without changes when the email belongs to a passenger,
because it never promotes an account, and when a variable is missing.

### Further staff accounts

The bootstrap command is only for the first staff account. A signed-in staff member creates every
further one through core's API (the web screen is
[issue #157](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/157)):

```text
POST /api/v1/admin/accounts
Authorization: Bearer <staff access token>

{"email": "rui@example.org", "password": "<initial password, 12 to 200 characters>", "display_name": "Rui"}
```

It answers `201` with the new account, role `staff`, and never returns the password. An email that any
account already has, passenger or staff, answers `409 EMAIL_ALREADY_REGISTERED` and changes nothing: a
passenger is never promoted. A retry after a lost response also answers `409`; check the result with
`GET /api/v1/admin/accounts?role=staff`, which lists every active staff account, oldest first. Each
creation is in the [audit trail](#audit-trail) with the acting staff account.

Share the initial password with the new colleague out of band, never in a ticket or chat channel that
others read. They change it once self-service password change lands
([issue #158](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/158)).

### Signing keys per environment (ADR-008)

- Local: `make dev-keys` writes a pair into your git-ignored `.env`.
- CI development deployment: the deploy job of `.github/workflows/ci-cd.yml` generates a fresh pair
  in its first step and passes it to docker compose as shell variables, which override the
  placeholders of `.env.example`. The stack and the key are thrown away at the end of the job, so
  there is nothing to set up in GitHub, and pull requests from forks deploy the same way.
- Production (the university VM, deployed by `deploy-production` on pushes to `main`, ADR-006): the
  keys live only in the git-ignored `/opt/metroisjustabus/.env` on the VM. Before this change reaches
  `main`, a VM administrator adds a fresh pair there with
  `python infra/dev_keys.py /opt/metroisjustabus/.env`, which changes the two key lines and adds only
  broker passwords that are missing, and then runs the staff bootstrap command once. To rotate, run the same command and redeploy; tokens signed
  with the old key stop verifying and users log in again.

A missing or invalid key makes core exit at startup with an error naming `JWT_PRIVATE_KEY`, without
printing the value, so the deployment fails its health checks.

### Broker credentials per environment (ADR-016)

Each broker client connects as its own user with only the rights it needs: `core` (core-worker),
`ticketing`, `notification` (notification-worker) and `dlq-replay` (the operator tool). Their passwords
are `RABBITMQ_CORE_PASSWORD`, `RABBITMQ_TICKETING_PASSWORD`, `RABBITMQ_NOTIFICATION_PASSWORD` and
`RABBITMQ_DLQ_REPLAY_PASSWORD`; `RABBITMQ_PASSWORD` is the administrator's, used only to load the
definitions. The values come from the environment as for the key pair: `make dev-keys` locally,
generated per run in the CI development deployment, and the VM's `.env` in production. The broker sits
on an internal Compose network and publishes no port. See [broker-topology.md](docs/broker-topology.md#users-and-permissions).

## Managing the network as staff

Staff build the network in core: stops, and lines with their ordered stop sequence and the travel time
to each stop. Every endpoint needs a staff token (`401 AUTHENTICATION_REQUIRED` without one,
`403 FORBIDDEN` for a passenger).

| Method and path                                  | Does                                                    |
|--------------------------------------------------|---------------------------------------------------------|
| `GET /api/v1/admin/stops?status=`                | every stop by name, deactivated ones included           |
| `POST /api/v1/admin/stops`                       | create a stop from `name`, `latitude`, `longitude`      |
| `PATCH /api/v1/admin/stops/{stop_id}`            | change name or coordinates                              |
| `POST /api/v1/admin/stops/{stop_id}/deactivation` | retire a stop                                          |
| `GET /api/v1/admin/lines?status=`                | every line by code, with its stop sequence              |
| `POST /api/v1/admin/lines`                       | create a line from `code`, `name`, `stops` (2 or more)  |
| `PATCH /api/v1/admin/lines/{line_id}`            | change name or stops with their travel times            |
| `POST /api/v1/admin/lines/{line_id}/deactivation` | retire a line                                          |

`status` is optional: `active` or `deactivated`. The rules (`contracts/openapi/core-v1.yaml`):

- Names and codes are trimmed; blank ones are `400 VALIDATION_ERROR`. Every stop needs a latitude and a
  longitude.
- Line codes are stored as entered but unique regardless of case: `15e` next to `15E` is
  `409 LINE_CODE_TAKEN`, deactivated lines included.
- A line's code is fixed at creation, so past trips, tickets and validations keep showing the code
  they ran under; a `PATCH` naming `code` is `400 VALIDATION_ERROR`. To give a line another code,
  create a new line with it, move the schedules to it (FEAT-CORE-04), then deactivate the old line.
  Names and stop coordinates stay editable and show their current values everywhere.
- A line's `stops` are `{"stop_id": ..., "travel_minutes": ...}` in order. A sequence may not name the
  same stop twice in a row (`400`), but circular (`A, B, C, A`) and out-and-back (`A, B, C, B, D`)
  lines are fine. Every stop in it must exist and be active (`422 STOP_NOT_ACTIVE`).
- `travel_minutes` is the whole number of minutes from the line's first stop: `0` for the first stop,
  and for each later stop at least the previous stop's value (two stops in the same minute are fine),
  and at most `1440` (24 hours), so that a departure plus travel time never passes `47:59`.
  Anything else is `400 VALIDATION_ERROR`. Changing only travel times is an update like any other.
  A trip's stop times are its departure plus these travel times, so a change of stops or travel
  times recomputes, in the same request, every trip of the line that has not started yet (see
  [Schedules and trips as staff](#schedules-and-trips-as-staff)). A rename recomputes nothing.
- Deactivation is permanent: there is no reactivation, and a deactivated stop or line can no longer be
  changed (`422 STOP_NOT_ACTIVE`, `422 LINE_NOT_ACTIVE`). Repeating a deactivation answers `200` with
  the current state. For a temporary closure, register a diversion instead and keep the stop active.
- `422 STOP_IN_USE`: an active line's sequence holds the stop, a scheduled trip still has to serve it
  or use it as alternative stop, or an open diversion names it as alternative stop. Remove it from the
  lines first, and wait until those trips have run or the diversion is over.
- `422 LINE_IN_USE`: a scheduled trip of the line has not finished running. Withdraw the line's
  schedules first, which withdraws their trips.
- `409 CONCURRENT_CHANGE`: another staff member's change held the same stop or line for longer than
  the lock timeout (100 ms). Nothing was changed; send the request again. `503
  DEPENDENCY_UNAVAILABLE` instead means core's database is down or too slow.

Every change writes one `core.stop.*` or `core.line.*` event to core's outbox; requests that change
nothing write none.

With the topology running and the first staff account created, log in and build a small line (the
password is read from `.env`, so it stays out of shell history):

```text
set -a; . ./.env; set +a
TOKEN=$(curl -s localhost:8000/api/v1/sessions -H 'Content-Type: application/json' \
  -d "{\"email\": \"$STAFF_BOOTSTRAP_EMAIL\", \"password\": \"$STAFF_BOOTSTRAP_PASSWORD\"}" \
  | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"
stop() {
  curl -s localhost:8000/api/v1/admin/stops -H "$AUTH" -H 'Content-Type: application/json' \
    -d "{\"name\": \"$1\", \"latitude\": $2, \"longitude\": $3}" | jq -r .stop_id
}
A=$(stop "Praça do Comércio" 38.707751 -9.136592)
B=$(stop "Cais do Sodré" 38.706072 -9.144537)
C=$(stop "Algés" 38.702167 -9.228703)
LINE=$(curl -s localhost:8000/api/v1/admin/lines -H "$AUTH" -H 'Content-Type: application/json' \
  -d "{\"code\": \"15E\", \"name\": \"Praça do Comércio - Algés\", \"stops\": [
        {\"stop_id\": \"$A\", \"travel_minutes\": 0},
        {\"stop_id\": \"$B\", \"travel_minutes\": 4},
        {\"stop_id\": \"$C\", \"travel_minutes\": 15}]}" \
  | jq -r .line_id)
```

Rename a stop, shorten the line with a slower travel time, and retire what is no longer used:

```text
curl -s -X PATCH localhost:8000/api/v1/admin/stops/$B -H "$AUTH" \
  -H 'Content-Type: application/json' -d '{"name": "Cais do Sodré (Terminal)"}'
curl -s -X PATCH localhost:8000/api/v1/admin/lines/$LINE -H "$AUTH" \
  -H 'Content-Type: application/json' \
  -d "{\"stops\": [{\"stop_id\": \"$A\", \"travel_minutes\": 0}, {\"stop_id\": \"$B\", \"travel_minutes\": 6}]}"
curl -s -X POST localhost:8000/api/v1/admin/stops/$C/deactivation -H "$AUTH"
curl -s -X POST localhost:8000/api/v1/admin/stops/$A/deactivation -H "$AUTH"   # STOP_IN_USE
curl -s -X POST localhost:8000/api/v1/admin/lines/$LINE/deactivation -H "$AUTH"
curl -s "localhost:8000/api/v1/admin/stops?status=deactivated" -H "$AUTH"
curl -s localhost:8000/api/v1/admin/lines -H "$AUTH"
```

## Schedules and trips as staff

Schedules say when a line runs, and core generates the trips from them. A schedule belongs to one line
and has a name, the ISO days of the week it applies on (`1` Monday to `7` Sunday), a window of at most
90 service days (`valid_from` to `valid_to`), a `priority` (`0` for the base schedule) and its template
trips. A template trip is only a `departure`, from `00:00` to `23:59`, and a `capacity`. Two template
trips may depart at the same minute: that is a second bus for a busy run. Stop times are never typed
in: each stop's time is the departure plus the stop's `travel_minutes` on the line, as a local time
of the service day that may pass midnight (a `23:30` run reaches a stop 40 minutes on at `24:10`).

| Method and path                                        | Does                                                  |
|--------------------------------------------------------|-------------------------------------------------------|
| `GET /api/v1/admin/schedules?line_id=`                 | every schedule, of every status, optionally one line's |
| `POST /api/v1/admin/schedules`                         | create a draft schedule with its template trips       |
| `GET /api/v1/admin/schedules/{schedule_id}`            | a schedule and its template trips with stop times     |
| `POST /api/v1/admin/schedules/{schedule_id}/publication` | publish a draft and generate its trips              |
| `POST /api/v1/admin/schedules/{schedule_id}/withdrawal` | withdraw a schedule                                  |
| `PUT /api/v1/admin/trips/{trip_id}/capacity`           | set the capacity of one trip                          |

A schedule goes `draft` -> `published` -> `withdrawn`:

- **Drafts** generate nothing and are not edited: to change one, withdraw it (it is discarded, with no
  trip and no event) and create a new one. Its stop times always follow the line as it is now.
- **Publishing** generates one trip, with a random `trip_id` and the template's capacity, for each
  template trip on each day of the window from today on. Days already past and runs of today that
  have already departed are skipped, so a window that started in the past is fine. Publishing again
  answers `200` and changes nothing.
- **Priorities.** On each day, the published schedule of the line with the highest priority covering
  that day wins, so overrides stack: base `0`, a holiday `1`, a special event `2`. Publishing an
  override withdraws the other schedules' trips of its days that have not started; withdrawing it
  brings back, with their own `trip_id`s, the trips of the schedule that wins next.
- **Withdrawing** a published schedule withdraws its trips that have not started and reconciles its
  days as above. A withdrawn schedule is never published again. Withdrawing again answers `200`.
- **Started trips keep their times.** A trip has started once its first stop's expected time has
  passed. From then on nothing changes it: not an override, a withdrawal, a line edit or a capacity
  change. Before that, a change of the line's stops or travel times recomputes it in place, keeping
  its `trip_id` and capacity, and a withdrawn trip is recomputed when it comes back.
- **Capacity.** A trip starts with its template's capacity. Staff may set another one for a single
  `scheduled` trip that has not started; later recomputes keep it, and sending the same capacity again
  changes nothing.

The errors to expect:

- `409 SCHEDULE_CONFLICT`: a published schedule of the line with the same priority shares a day. Give
  the override a higher priority.
- `422 SCHEDULE_STATE_INVALID`: the schedule is withdrawn. Create a new one.
- `422 INVALID_SCHEDULE`: `valid_to` is before `valid_from`, the window is longer than 366 days, or (at
  publication) the whole window is in the past.
- `422 LINE_NOT_ACTIVE`: the line is deactivated.
- `422 TRIP_STATE_INVALID`: the trip is withdrawn or cancelled, or has started.

Publishing and withdrawing write one `core.schedule.published` or `core.schedule.withdrawn` event, and
each trip they change writes `core.trip.scheduled`, `core.trip.withdrawn` or `core.trip.reinstated`.
A line edit writes one `core.line.updated` plus `core.trip.scheduled` for each recomputed trip, and a
capacity override writes `core.trip.updated`. Publication and a line edit touch only the rolling 7-day
window (ADR-017): a line with 60 runs a day writes at most 420 trips in one request, whatever the schedule's
length. The `trip-window` task of `core-worker` stores each later day as it enters the window, and
`GET /api/v1/trips?include_projected=true` lists the trips not stored yet as projected.

In the same shell as the network example above (it uses `AUTH` and `stop`), build line 728 and
publish a base schedule for the next two weeks. The dates come from `jq`, so the commands run as they
are on any day:

```text
X=$(stop "Restauradores" 38.715 -9.1415)
Y=$(stop "Marquês de Pombal" 38.7253 -9.1500)
Z=$(stop "Colégio Militar" 38.7531 -9.1888)
LINE728=$(curl -s localhost:8000/api/v1/admin/lines -H "$AUTH" -H 'Content-Type: application/json' \
  -d "{\"code\": \"728\", \"name\": \"Restauradores - Colégio Militar\", \"stops\": [
        {\"stop_id\": \"$X\", \"travel_minutes\": 0},
        {\"stop_id\": \"$Y\", \"travel_minutes\": 40},
        {\"stop_id\": \"$Z\", \"travel_minutes\": 75}]}" \
  | jq -r .line_id)
TODAY=$(jq -nr 'now | strftime("%Y-%m-%d")')
LAST=$(jq -nr 'now + 13 * 86400 | strftime("%Y-%m-%d")')
TOMORROW=$(jq -nr 'now + 86400 | strftime("%Y-%m-%d")')
schedule() {  # name, priority, from, to, trips
  curl -s localhost:8000/api/v1/admin/schedules -H "$AUTH" -H 'Content-Type: application/json' \
    -d "{\"line_id\": \"$LINE728\", \"name\": \"$1\", \"days_of_week\": [1, 2, 3, 4, 5, 6, 7],
         \"priority\": $2, \"valid_from\": \"$3\", \"valid_to\": \"$4\", \"trips\": $5}" \
    | jq -r .schedule_id
}
BASE=$(schedule "Line 728 every day" 0 "$TODAY" "$LAST" \
  '[{"departure": "07:15", "capacity": 80}, {"departure": "23:30", "capacity": 40}]')
curl -s localhost:8000/api/v1/admin/schedules/$BASE -H "$AUTH" \
  | jq '.trips[] | [.departure, [.stop_times[].local_time]]'   # 07:55 and 08:30, 24:10 and 24:45
curl -s -X POST localhost:8000/api/v1/admin/schedules/$BASE/publication -H "$AUTH"
curl -s "localhost:8000/api/v1/trips?line_id=$LINE728&limit=500" | jq '.items | length'   # 28, less today's runs that have already left
```

Override tomorrow with a holiday schedule, see a second override of the same priority refused, then
withdraw the holiday so the base trips come back:

```text
HOLIDAY=$(schedule "Holiday" 1 "$TOMORROW" "$TOMORROW" '[{"departure": "09:00", "capacity": 60}]')
curl -s -X POST localhost:8000/api/v1/admin/schedules/$HOLIDAY/publication -H "$AUTH"
tomorrow() {
  curl -s "localhost:8000/api/v1/trips?line_id=$LINE728&service_day_from=$TOMORROW&service_day_to=$TOMORROW" \
    | jq -c '[.items[] | [.stops[0].local_time, .status]] | sort'
}
tomorrow   # [["07:15","withdrawn"],["09:00","scheduled"],["23:30","withdrawn"]]
SAME=$(schedule "Also a holiday" 1 "$TOMORROW" "$TOMORROW" '[{"departure": "10:00", "capacity": 60}]')
curl -s -X POST localhost:8000/api/v1/admin/schedules/$SAME/publication -H "$AUTH"   # SCHEDULE_CONFLICT
curl -s -X POST localhost:8000/api/v1/admin/schedules/$HOLIDAY/withdrawal -H "$AUTH"
tomorrow   # [["07:15","scheduled"],["09:00","withdrawn"],["23:30","scheduled"]]
```

Make the second stop slower, see every trip that has not started follow it, and raise the capacity of
the last trip:

```text
curl -s -X PATCH localhost:8000/api/v1/admin/lines/$LINE728 -H "$AUTH" \
  -H 'Content-Type: application/json' \
  -d "{\"stops\": [{\"stop_id\": \"$X\", \"travel_minutes\": 0},
        {\"stop_id\": \"$Y\", \"travel_minutes\": 45}, {\"stop_id\": \"$Z\", \"travel_minutes\": 75}]}"
curl -s "localhost:8000/api/v1/trips?line_id=$LINE728&limit=500" \
  | jq -c '[.items[] | select(.status == "scheduled") | .stops[1].local_time] | unique'
# ["08:00","24:15"]; a run already under way keeps its 07:55 or 24:10
TRIP=$(curl -s "localhost:8000/api/v1/trips?line_id=$LINE728&limit=500" \
  | jq -r '.items | max_by(.service_day + .stops[0].local_time) | .trip_id')
curl -s -X PUT localhost:8000/api/v1/admin/trips/$TRIP/capacity -H "$AUTH" \
  -H 'Content-Type: application/json' -d '{"capacity": 100}' | jq .capacity   # 100
```

## Disruptions as staff

Staff tell passengers about delays, cancellations and diversions, and core applies each one to the
trips it covers, so departures, trip reads, the timetable and trip events all show the change. Every
endpoint needs a staff token (`401 AUTHENTICATION_REQUIRED` without one, `403 FORBIDDEN` for a
passenger); the public read `GET /api/v1/disruptions` is described under passenger consultation.

| Method and path                                             | Does                                               |
|-------------------------------------------------------------|----------------------------------------------------|
| `POST /api/v1/admin/disruptions`                            | register a disruption and apply it to its trips    |
| `POST /api/v1/admin/disruptions/preview`                    | the lines, stops and trips it would cover, unsaved |
| `PATCH /api/v1/admin/disruptions/{disruption_id}`           | change `description`, `ends_at` or `delay_minutes` |
| `POST /api/v1/admin/disruptions/{disruption_id}/resolution` | end it now and keep it as history                  |
| `POST /api/v1/admin/disruptions/{disruption_id}/withdrawal` | take it back, as if it had never applied           |
| `GET /api/v1/admin/disruptions`                             | list disruptions in any status, newest first       |
| `GET /api/v1/admin/disruptions/{disruption_id}`             | read one disruption in any status                  |

A disruption has a `type`, a passenger-facing `description`, a `starts_at`, an optional `ends_at` and
a scope that depends on the type:

- **Delay:** exactly one trip in `trip_ids`, `delay_minutes`, and `delay_from_sequence`, the first
  stop of the trip that is late (`1` is the first stop).
- **Cancellation:** either `line_ids` (the lines' trips in the window) or `trip_ids` (those trips),
  never both.
- **Diversion:** `line_ids` and `stops`, each `{"stop_id": ..., "alternative_stop_id": ...}`: a stop
  of one of the lines that is not served, and optionally an active stop to use instead.

How core applies it:

- **The window** runs from `starts_at` to the earlier of `ends_at` and the resolution, open-ended
  when neither is set. A withdrawn disruption has no window. The status is derived from the window and
  the clock: `planned`, then `active` at `starts_at` without any write, `resolved` once the window has
  ended, or `withdrawn`.
- **Trips are matched by `scheduled_at`,** never by the delayed `expected_at`, so a late bus does not
  drift into or out of a cancellation. A line cancellation covers the trips whose first stop is
  scheduled inside the window, and a diversion the stops scheduled inside it. Named trips are covered
  whatever the window's start (staff chose them): a cancellation by trips cancels a trip whose first
  stop is scheduled before the window's end, and a delay shifts each stop from `delay_from_sequence`
  scheduled before it.
- **The past is not rewritten.** A stop whose `expected_at` has passed keeps its times, and a finished
  trip never changes. A running trip can still be cancelled or delayed for its remaining stops.
- **Disruptions combine.** Two delays of one trip add up. A cancellation keeps the delay underneath,
  so withdrawing it brings the trip back still late. When two diversions name one stop, the one
  registered last applies until it ends, then the earlier one applies again.
- **Later trips are covered too.** Trips generated afterwards, by publishing a schedule or by a line
  edit, get every open disruption that covers them. `trip_ids` lists every trip the disruption ever
  affected and never shrinks.
- **A cancelled trip that comes back** (the cancellation is shortened, resolved or withdrawn before the
  trip departs) takes the stops and times its line has now, under the same `trip_id`. If its schedule
  no longer wins that day, or its line was deactivated, it is withdrawn instead.

To change a disruption:

- **Change a delay by updating it.** `PATCH` with the new `delay_minutes` replaces the minutes; a second
  delay for the same trip would add to the first.
- **Change the scope by withdrawing and registering again.** Type, lines, stops and trips are fixed at
  registration. Moving `ends_at` is fine: a line cancellation or diversion then covers the trips of the
  new window.
- **After a line edit, check a delay's `delay_from_sequence`.** It is a stop number, and a stop added
  before it moves the delay one stop earlier. Withdraw the delay and register it again on the stop you
  mean.
- **Resolve** when the disruption is over earlier than planned: later stops go back to their times.
  **Withdraw** when it was registered by mistake: its effects are removed from everything that has not
  passed. Either way the disruption is kept and stays a timetable notice over the window it had.

**Retries are safe with an `Idempotency-Key`.** Send a fresh random UUID with each registration you
mean, and the same one when you retry it, for example after a timeout: the retry answers `201` with
the first result and changes nothing. The same key with another body answers `409 IDEMPOTENCY_CONFLICT`.
Without a key, every request registers a new disruption.

The errors to expect:

- `400 VALIDATION_ERROR`: a malformed body, or (at registration) an `ends_at` at or before `starts_at`;
  a malformed filter, cursor or `limit` of the list, or a `from` not before `until`.
- `404 DISRUPTION_NOT_FOUND`: no disruption with this id.
- `409 CONCURRENT_CHANGE`: another write held the same line, stop or trip, for example a publication
  of the line. Retry (with the same `Idempotency-Key` for a registration).
- `409 IDEMPOTENCY_CONFLICT`: the key was used for another body.
- `422 INVALID_DISRUPTION_SCOPE`: the scope does not fit the type, a line is not active, a stop is not
  on the lines, an alternative stop is not active, a named trip is withdrawn or finished, or
  `delay_from_sequence` is past the trip's last stop; on update, `delay_minutes` for another type or
  an `ends_at` at or before `starts_at`.
- `422 DISRUPTION_CLOSED`: the disruption is already resolved or withdrawn.

Each operation writes one `core.disruption.registered`, `.updated`, `.resolved` or `.withdrawn` event,
and one event per trip it changes, carrying the disruption's id as `cause_disruption_id`:
`core.trip.cancelled`, `core.trip.reinstated` when a cancellation is lifted, `core.trip.withdrawn`
when a lifted trip's schedule lost its day, else `core.trip.delayed` when times changed, else
`core.trip.diverted`. An update that changes nothing writes nothing. A long cancellation of a busy line
writes many trips in one request, like publishing a schedule.

In the same shell as the schedule example above (it uses `AUTH`, `LINE728`, `TOMORROW` and
`tomorrow`), preview a cancellation of tomorrow morning, register it, retry it, then withdraw it:

```text
KEY=$(python3 -c 'import uuid; print(uuid.uuid4())')
CANCEL="{\"type\": \"cancellation\", \"description\": \"Line 728 does not run tomorrow morning.\",
  \"starts_at\": \"${TOMORROW}T05:00:00Z\", \"ends_at\": \"${TOMORROW}T11:00:00Z\",
  \"line_ids\": [\"$LINE728\"]}"
curl -s localhost:8000/api/v1/admin/disruptions/preview -H "$AUTH" \
  -H 'Content-Type: application/json' -d "$CANCEL" | jq '.trip_ids | length'   # 1, the 07:15 run
register() {
  curl -s localhost:8000/api/v1/admin/disruptions -H "$AUTH" -H "Idempotency-Key: $KEY" \
    -H 'Content-Type: application/json' -d "$CANCEL" | jq -r .disruption_id
}
DISRUPTION=$(register)
register   # the same id: the retry changed nothing
tomorrow   # [["07:15","cancelled"],["09:00","withdrawn"],["23:30","scheduled"]]
curl -s -X POST localhost:8000/api/v1/admin/disruptions/$DISRUPTION/withdrawal -H "$AUTH" \
  | jq -r .status   # withdrawn
tomorrow   # [["07:15","scheduled"],["09:00","withdrawn"],["23:30","scheduled"]]
```

To find a disruption, list them: `GET /api/v1/admin/disruptions` returns every disruption whatever its
status, so resolved and withdrawn ones stay available as history, and
`GET /api/v1/admin/disruptions/{disruption_id}` reads one, with every trip it ever affected. The
list's filters are optional and combine:

- `status`: `planned`, `active`, `resolved` or `withdrawn`, derived now as above. A disruption whose
  window ended without anyone resolving it is `resolved`.
- `line_id` and `stop_id`: as in the public read. A stop matches a disruption naming it, or one naming
  no stops whose line, while active, serves it. A line-wide disruption of a line deactivated later is
  found by its line or its period, not by a stop.
- `from` and `until`: a period of UTC instants, `until` excluded. A disruption is in the period when
  its window overlaps it: from `starts_at` to the earliest of `ends_at`, the resolution and the
  withdrawal, open-ended when none is set. One withdrawn or resolved before it started counts at its
  `starts_at`, where staff look for what was planned. For a Lisbon calendar day, send that day's UTC
  bounds; a day when the clocks change simply lasts 23 or 25 hours. `from` must be before `until`.

Items are newest first: by `starts_at`, then `disruption_id`, both descending. A page holds at most
`limit` items (1 to 500, default 100); pass `next_cursor` as `cursor` to read the next page, until it
is `null`. `starts_at` never changes, so a disruption keeps its place while others edit, resolve or
withdraw it.

Continuing the example, find the withdrawn cancellation among tomorrow's disruptions, then read it:

```text
curl -s "localhost:8000/api/v1/admin/disruptions?status=withdrawn&from=${TOMORROW}T00:00:00Z" \
  -H "$AUTH" | jq -r --arg id "$DISRUPTION" '.items[].disruption_id == $id'   # true
curl -s localhost:8000/api/v1/admin/disruptions/$DISRUPTION -H "$AUTH" \
  | jq -c '[.status, (.trip_ids | length)]'   # ["withdrawn",1]
```

## Audit trail

Core records every staff change it commits, so staff can answer "who changed this, when, and to
what?". Entries are written in the same transaction as the change: a change is never stored without
its entry. If the entry cannot be written, the request answers `503 DEPENDENCY_UNAVAILABLE` and
nothing is stored.

**What is recorded:** one entry for each of these 15 staff operations, when it changes something:

- stops and lines: create, update, deactivate;
- schedules: create (a draft too), publish, withdraw (a discarded draft too);
- trips: capacity override;
- disruptions: register, update, resolve, withdraw;
- staff accounts: create.

A command that recomputes thousands of trips still writes one entry. Its `correlation_id` is the one
on every event the command wrote, trip events included, so the two can be joined.

**What is not recorded:** requests that change nothing (an unchanged update, a repeated deactivation,
publication or withdrawal, the same capacity again, a retry with the same `Idempotency-Key`), rejected
requests, previews, reads, logins and passenger actions.

Each entry holds the acting staff account's id, the entity type and id, the action, the request's
`correlation_id`, the instant in UTC and, as `snapshot`, the body the request answered. The difference
between two consecutive entries of one entity is what changed. A staff account entry is the exception:
its snapshot holds only `account_id`, `role` and `created_at`, never the email or display name, because
entries are never deleted. Entries are never edited or deleted: the database refuses any `UPDATE` or
`DELETE` from core's application account, except the anonymisation below.

**The actor is an account id only**, never a name or email. To mark your own entries, compare
`actor_account_id` with the `sub` of your access token.

**Anonymisation after two years.** Two calendar years after an entry, its `actor_account_id` is set to
`null`; the rest of the entry is kept indefinitely, as history (`docs/data-retention.md`).

Staff read the trail with `GET /api/v1/admin/audit-entries`, newest first, in pages linked by
`next_cursor`. Every filter is optional and they combine:

| Query parameter    | Keeps                                                                |
|--------------------|----------------------------------------------------------------------|
| `from`, `until`    | entries at or after `from` and before `until`, instants with a zone  |
| `entity_type`      | `stop`, `line`, `schedule`, `trip`, `disruption` or `account`        |
| `entity_id`        | one entity's history                                                 |
| `actor_account_id` | one staff account's changes (anonymised entries never match)         |
| `cursor`, `limit`  | the next page; 1 to 500 entries per page, 100 by default             |

A malformed filter, or a `from` that is not before `until`, answers `400 VALIDATION_ERROR`. Write `+`
in an offset as `%2B` in a URL, or it is read as a space. Past trips at a stop, for the same kind of
question, come from the public `GET /api/v1/trips?stop_id=`, with its service-day filters.

In the same shell as the disruption example above (it uses `AUTH` and `DISRUPTION`), read that
disruption's history:

```text
curl -s "localhost:8000/api/v1/admin/audit-entries?entity_type=disruption&entity_id=$DISRUPTION" \
  -H "$AUTH" | jq -c '[.items[] | [.action, .snapshot.status]]'
# [["withdrawn","withdrawn"],["registered","planned"]]: the retry left no entry
```

## Passenger consultation

Passengers read the network without an account. These seven reads need no token, and an
`Authorization` header sent with them is ignored, even an expired one:

| Method and path                                   | Answers                                                       |
|---------------------------------------------------|---------------------------------------------------------------|
| `GET /api/v1/lines`                               | the active lines, by code                                     |
| `GET /api/v1/lines/{line_id}`                     | a line with its stops in order and their `travel_minutes`     |
| `GET /api/v1/stops?name=`                         | the active stops by name, optionally whose name contains `name` |
| `GET /api/v1/stops/{stop_id}`                     | a stop and the ids of the active lines serving it             |
| `GET /api/v1/lines/{line_id}/timetable?date=`     | what is planned: the line's template trips on that date, and its disruption notices |
| `GET /api/v1/stops/{stop_id}/departures?from=&limit=` | what is running: the next departures at the stop across all lines |
| `GET /api/v1/disruptions?line_id=&stop_id=`       | the active and planned disruptions                            |

- **Deactivated lines and stops** stay readable by id, with `status: deactivated`, because past trips,
  tickets and notifications link to them. They are never listed, a deactivated stop has no `line_ids`,
  and their timetable and departures are empty. An unknown id answers `404` (`LINE_NOT_FOUND`,
  `STOP_NOT_FOUND`), and a malformed id or query value `400 VALIDATION_ERROR`.
- **Stop search** ignores case and takes `name` literally: `%` and `_` are characters, not wildcards.
  `name` is 1 to 200 characters.
- **Timetable.** The published schedule with the highest priority covering the date applies, and its
  template trips are listed by departure with the local time at every stop of the line as it is now.
  Times past midnight read `24:35`, and a daylight-saving day shows the same local times as any other.
  With no published schedule for the date, `schedule_id` is `null` and `trips` is empty. `notices`
  holds the line's disruptions that touch the date, including resolved ones over the time they were in
  effect and those naming the date's trips that run past midnight. Withdrawn disruptions are never
  notices.
- **Departures** are the stop times at the stop expected at or after `from` (default now), ordered by
  expected time, at most `limit` (default 10, maximum 50). Cancelled trips are listed so passengers see
  the cancellation; withdrawn trips are not, and a trip's last stop is never a departure. A stop that a
  diversion skips shows `not_served: true` and the `alternative_stop_id`.
- **Disruption filters.** `line_id` keeps the disruptions of that line. `stop_id` keeps those naming the
  stop, and those naming no stop that cover an active line serving it: a line-wide cancellation reaches
  every stop of its line, a diversion only the stops it names. With both, both must match. Status is
  derived: `planned` before `starts_at`, `active` inside the window, `resolved` once staff resolve it or
  its `ends_at` has passed.

**Limitation.** A diverted trip is not listed in the departures of its alternative stop. Core stores
no time there, and showing the skipped stop's time would be wrong by the length of the detour. The
trip appears at its own stop, not served, naming the alternative. Timing at the alternative stop comes
with disruption management (FEAT-CORE-06, issue #53).

In the same shell as the schedule example above (it uses `LINE728`, `X` and `TODAY`):

```text
curl -s localhost:8000/api/v1/lines | jq -c '[.items[].code]'
curl -s localhost:8000/api/v1/lines/$LINE728 | jq -c '[.status, [.stops[].travel_minutes]]'
curl -s "localhost:8000/api/v1/stops?name=marq" | jq -c '[.items[].name]'   # ["Marquês de Pombal"]
curl -s localhost:8000/api/v1/stops/$X | jq -c .line_ids
curl -s "localhost:8000/api/v1/lines/$LINE728/timetable?date=$TODAY" \
  | jq -c '[.schedule_id != null, [.trips[].departure], (.notices | length)]'
curl -s "localhost:8000/api/v1/stops/$X/departures?limit=3" | jq -c '[.items[] | [.local_time, .status]]'
curl -s "localhost:8000/api/v1/disruptions?stop_id=$X" | jq -c '[.items[].status]'
```

### Measuring consultation performance

NFR-PRF-01 asks each consultation read to answer within 500 ms at the 95th percentile under nominal
load: about 20 lines of 25 stops, a 90-day schedule of about 100k trips, and 10 concurrent clients. Two
checks cover it:

- **In CI**, `core/tests/integration/test_consultation_performance.py` seeds that volume once and fails
  if the departures, timetable notice or disruption queries scan `trips` or `trip_stop_times`
  sequentially. It checks query plans, not timing, so it does not depend on the runner's speed.
- **On demand**, `make test-performance` measures timing. On a fresh `make compose-up`, it seeds the
  nominal volume into the local compose database and sends 300 requests per read with 10 workers. It
  prints the median and 95th percentile of each read, and fails if any p95 is above 200 ms (the web's
  per-attempt timeout, stricter than the requirement) or any response is not `200`.

```text
make compose-up
make test-performance
docker compose --env-file .env down -v   # removes the seeded volume and every other compose volume
```

The seeding refuses to run when the core database already holds lines, so it never doubles the
volume or mixes with your own data: start from an empty database (`down -v`, then `compose-up`). It
takes about a minute and a half. The target talks to the local compose project only; never point it at
a deployed environment. Rerun it after a change to these reads, their SQL or core's indexes, and
record the p95s in the change's `review.md`.

## Demo data

`make demo-seed` creates the same fictional demo data in any environment, through the public APIs behind
the web proxy (`/api/core`, `/api/ticketing`, `/api/notification`), never through a database
(seed-demo-data, issue #148). It needs only `make` and `python3` (3.11 or later, as in CI) with its
standard library, on any machine that reaches the web address. Where the interpreter has another name,
pass it as `DEMO_PYTHON`, for example `make demo-seed DEMO_PYTHON=python`. It creates:

- 22 stops and 4 lines. `Central Square` is an interchange of lines 10, 20 and 40, `Riverside Station`
  of 10 and 30, and `Market Hall` of 20 and 30. Three pairs of stops of different lines stand
  100-150 m apart, so a diversion can name one as the other's alternative: `Library Corner` (10) and
  `Library Gardens` (40), `Clock Tower` (10) and `Museum Steps` (20), `Pine Street` (20) and
  `Chapel Hill` (40).
- Per line, the schedules `Demo weekdays` (Monday-Friday) and `Demo weekends`, valid for 30 days from the
  run's service day in Lisbon, and published. They generate about 9,000 trips. Line 10 runs every
  10-15 min; lines 20 and 40 run past midnight (last arrivals about 24:29 and 24:25); line 30 has a
  capacity of 10, so occupancy fills quickly; line 40 also runs every 30 min at night, so one of its
  trips is under way at any hour.
- The ticket types `Single journey` (1.60 EUR, 90 min), `10 journeys` (14.00 EUR, 30 days) and
  `24-hour pass` (6.50 EUR, up to 50 journeys).
- The passenger `Demo Passenger`, who follows line 10 and the stop `Market Hall`, with notifications on
  for every event type. Line 10 does not serve Market Hall, so a disruption of line 20 or 30 there
  reaches the passenger through the stop.

It registers no disruption. #149's `disrupt.py` does that on demand, with the shared module
`infra/demo/client.py`.

The seed reads these variables, and nothing else, from the environment. `make demo-seed` loads them from
the git-ignored file named by `DEMO_ENV_FILE` (default `.env`) with `set -a`; no secret is ever an
argument, and none is printed. Passwords that still start with `replace-with-`, the placeholders of
`.env.example`, are refused.

| Variable | Use | Production value lives in |
|---|---|---|
| `DEMO_BASE_URL` | the web address, `http://localhost:8080` locally and on the VM | the VM's `/opt/metroisjustabus/.env` |
| `STAFF_BOOTSTRAP_EMAIL`, `STAFF_BOOTSTRAP_PASSWORD` | the staff sign-in, the account of the staff bootstrap | already in the VM's `.env` |
| `DEMO_PASSENGER_EMAIL`, `DEMO_PASSENGER_PASSWORD` | the demo passenger, registered by the seed (password at least 12 characters) | the VM's `.env` |

Always run the dry run first. It signs in and looks everything up, then prints what it would create,
publish or replace, and writes nothing.

Locally, on a fresh stack: in `.env`, give `STAFF_BOOTSTRAP_PASSWORD` and the three `DEMO_*` variables
real values before the staff bootstrap. A staff account already bootstrapped with the placeholder
password needs a fresh database (`docker compose --env-file .env down -v`).

```text
make dev-keys
make compose-up
set -a; . ./.env; set +a
docker compose --env-file .env run --rm -e STAFF_BOOTSTRAP_EMAIL -e STAFF_BOOTSTRAP_PASSWORD \
  core python -m core.accounts.bootstrap_staff
make demo-seed ARGS=--dry-run
make demo-seed
```

In production, the seed runs after its merge has been deployed, from the deploy checkout in
`/opt/metroisjustabus`, which then holds `infra/demo/`. Running it changes no tracked file there, so it
never gets in the way of the next deploy; never switch that checkout to another commit to run it. A team
member with access to the VM first adds `DEMO_BASE_URL=http://localhost:8080` and `DEMO_PASSENGER_*` to
`/opt/metroisjustabus/.env`. They review the dry run's plan before the real run, and watch the broker
dashboard while the schedules are published (`docs/broker-operations.md`). Publication sends one
`core.trip.scheduled` per trip.

```text
cd /opt/metroisjustabus
git log -1 --format=%h                           # must be the deployed commit
curl -s http://localhost:8080/api/core/version   # ... and match production's; record both with the output
make demo-seed ARGS=--dry-run
make demo-seed
```

The output starts with the run's correlation id, which every request carries, then lists one line per
entity (`created`, `exists`, `published`, `skipped`, `replaced` or `warning`) and ends with a summary.
It exits with 0, with or without warnings; 1 when a request fails, after printing its method, path,
status, `error.code` and `correlation_id`; and 2 when a variable is missing or a placeholder.

- **Running it again is safe.** It finds what exists by name (stops, schedules within their line,
  ticket types) or by code (lines), so a second run creates nothing. It publishes a schedule it finds as
  a draft, and leaves alone a line that staff have edited since, with a warning.
- **A failed run is simply run again.** The seed does not retry (TD-010): it stops at the first error,
  and every entity it completed is valid, so the next run continues from there.
- **Run one seed at a time.** Stop names are not unique, so two seeds at once could create duplicate
  stops.
- **The schedules end 30 days after the run.** Later runs warn that their window has passed. Staff then
  publish successor schedules through the API.

Recovery: the seeded data is ordinary data of each backend, and nothing can be hard-deleted. Staff
withdraw the schedules, deactivate the lines and stops, and deactivate the ticket types (`PUT` with
`active: false`). The demo passenger deletes their own account. A later seed creates new stops and
ticket types, but stops with an error at a deactivated line, because its code stays taken. No component
has code to roll back; reverting the change removes only the scripts.
