# Proposal

## Why

A fresh deployment has no network, trips or ticket types. Creating them by hand through the staff API is slow,
and each environment ends up with different data. The demo for the final delivery on 2026-12-11 needs the same
data everywhere, shaped for what it shows:

- boarding validation (#131) needs a trip running at any hour;
- indirect matching (FR-NOT-01) needs stops shared by lines;
- occupancy (FR-OCC-05) needs a trip with a small capacity.

This change adds one repeatable command that creates that data through the public APIs in any environment and
can safely be run again (issue #148).

Requirements: NFR-DEP-03 (Must), NFR-SEC-02 (Must)

The seed implements no functional requirement. It supports the demo of FR-INF-01..08, FR-NET-01..04,
FR-TKT-01, FR-SUB-01, FR-SUB-03 and FR-OCC-05, which are implemented and tested by their own changes.

## What Changes

- New `infra/demo/seed.py`, run with `make demo-seed`. With `--dry-run` it prints the plan and writes nothing.
  It creates, through the REST APIs behind the web proxy:
  - about 20 fictional stops, 3 of them interchanges, and 4 lines;
  - one line whose template trips have a capacity of 10;
  - per line, one weekday and one weekend schedule, valid for 30 days from the run, and published;
  - departures every 10-15 min until about 23:50. Lines with 40 min or more of travel end about 24:30, and
    one line also runs every 30 min overnight;
  - the ticket types single journey, 10 journeys and 24-hour pass;
  - a demo passenger who follows one line and one interchange stop, with every disruption type enabled.
- It registers no disruptions. #149's `disrupt.py` registers them on demand.
- New shared module `infra/demo/client.py`, which #149's `disrupt.py` also imports. It holds the HTTP client,
  the configuration and the staff sign-in.
- `.env.example` gains `DEMO_BASE_URL`, `DEMO_PASSENGER_EMAIL` and `DEMO_PASSENGER_PASSWORD`, with dummy
  values. Staff sign in with the existing `STAFF_BOOTSTRAP_EMAIL` and `STAFF_BOOTSTRAP_PASSWORD`.
- README gets a section "Demo data".
- New unit tests in `tests/test_demo_seed.py`.
- No new endpoint, event, migration, container or component behaviour.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The seed is tooling that calls existing endpoints and adds no behaviour to any component, so the change
sets `skip_specs: true` (precedent: `adopt-in-app-notifications`). The behaviour it exercises is already
specified in `network-management`, `ticketing`, `accounts`, `subscriptions` and `notifications`.

## Impact

- **core** (owns stops, lines, schedules, trips and accounts): no code change. It receives ordinary staff and
  passenger requests. Publishing the eight schedules generates about 9,000 trips, and core publishes one
  `core.trip.scheduled` per trip through its outbox, as it does for any schedule.
- **ticketing** (owns ticket types): no code change. It receives three ticket types through the staff API and
  fills its local trip copy from core's events.
- **notification** (owns subscriptions and preferences): no code change. It receives two subscriptions and one
  preference set through the passenger API, and consumes core's events as usual. Creations notify nobody.
- **web**: no code change. Its nginx proxy is the seed's only entry point (`/api/core`, `/api/ticketing`,
  `/api/notification`).
- **contracts/**: unchanged. The seed is a client of `contracts/openapi/core-v1.yaml`, `ticketing-v1.yaml`
  and `notification-v1.yaml`.
- **Events**: no new or changed event. The seed causes the events these endpoints already write.
- **Migrations**: none. The seed never writes to a database (invariant 10).
- **Tests**: unit tests in `tests/test_demo_seed.py`, which run in `make test` and CI. Manual checks are two
  local runs on a fresh `make compose-up`, and one production run whose output and commit are recorded as
  evidence.
- **Documents**: README section "Demo data". `.env.example` gets the three new variables, and its comment on
  `STAFF_BOOTSTRAP_*` names the demo scripts as readers.
- **Deployment configuration**: no change to compose, CI or the production VM. The seed runs on demand from
  any machine that reaches the web proxy.
- **Tooling**: a `demo-seed` target in the `Makefile`. No new dependency: the seed uses only Python's standard
  library.
- **Related work**: #149 (`disrupt.py`) imports the shared module and targets the seeded lines and
  interchanges. #100 will later limit publication to its rolling horizon without a change to the seed. The
  end-to-end tests of #160 keep their own per-run data and do not use the seed (#160 TD-003).
