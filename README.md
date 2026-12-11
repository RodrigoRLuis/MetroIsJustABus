<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="web/public/brand/logo-dark.svg">
  <img src="web/public/brand/logo-light.svg" alt="MetroIsJustABus logo: “m is just a bus”" width="260">
</picture>

# MetroIsJustABus

**A bus network platform for passengers and staff: lines, timetables, live disruptions, digital tickets,
boarding, occupancy and notifications, built as four services around an event broker.**

[![CI/CD](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/workflows/ci-cd.yml/badge.svg?branch=main)](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/workflows/ci-cd.yml)
[![AI PR review](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/workflows/ai-pr-review.yml/badge.svg)](https://github.com/RodrigoRLuis/MetroIsJustABus/actions/workflows/ai-pr-review.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Flask 3.1](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript 5.7](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)
![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![RabbitMQ 4](https://img.shields.io/badge/RabbitMQ-4-FF6600?logo=rabbitmq&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker_Compose-2496ED?logo=docker&logoColor=white)
![Spec-driven with OpenSpec](https://img.shields.io/badge/spec--driven-OpenSpec-FCBD1B)
![WCAG 2.1 AA](https://img.shields.io/badge/WCAG_2.1-AA-1B7F3B)

Automated Software Development · University of Coimbra · 2026/2027

</div>

> [!NOTE]
> MetroIsJustABus is an academic project, not a real transport service. Its logo was generated with AI tools, and
> its look is a parody that is not affiliated with, endorsed by or connected to Metro Mondego or any transit
> authority. All people, emails and places in the screenshots and demo data are fictional.

## Contents

1. [Overview](#1-overview)
2. [Features](#2-features)
3. [Architecture](#3-architecture)
4. [Tech stack and repository layout](#4-tech-stack-and-repository-layout)
5. [Getting started](#5-getting-started)
6. [Testing and quality](#6-testing-and-quality)
7. [CI/CD and deployment](#7-cicd-and-deployment)
8. [Operations](#8-operations)
9. [API guide](#9-api-guide)
10. [How we work](#10-how-we-work)
11. [Team and ownership](#11-team-and-ownership)
12. [Documentation map](#12-documentation-map)
13. [Known limitations](#13-known-limitations)

---

## 1. Overview

MetroIsJustABus runs a bus network end to end:

- **Passengers** browse lines, stops and timetables without an account, and see delays, cancellations and
  diversions as soon as staff register them. With an account they buy and board digital tickets, follow the lines,
  stops and trips they use, and get in-app notifications when one of them changes.
- **Staff** build the network, publish schedules that generate trips, register disruptions, manage ticket types,
  look up tickets and validations, follow trip occupancy and past activity, and read an audit trail of every staff
  change.

It is four independently deployable components, `web`, `core`, `ticketing` and `notification`, each owning its
own PostgreSQL database. They exchange domain events through RabbitMQ with a transactional outbox, so one service
can fail without taking the others down. The whole platform runs from one `docker compose` file, locally, in a
throwaway development deployment on every pull request, and on the production VM after every merge to `main`.

The project is spec-driven. Each change starts as an [OpenSpec](https://github.com/Fission-AI/OpenSpec) proposal
tied to the requirement IDs in [`requirements.md`](requirements.md). AI agents draft the specs, code and tests,
CI and an AI reviewer check them, and a teammate approves every merge (see [How we work](#10-how-we-work)).

| At a glance | |
|---|---|
| Requirements | 150 functional and non-functional requirements, each with a MoSCoW priority ([`requirements.md`](requirements.md)) |
| Specifications | 14 capability specs in [`openspec/specs/`](openspec/specs), built up by more than 50 archived changes |
| Decisions | 17 architecture decision records ([`docs/adr/`](docs/adr)), plus a `TD-` design log in every change |
| Contracts | 4 OpenAPI documents and 29 versioned event schemas ([`contracts/`](contracts)) |
| Languages | English and Portuguese (Portugal), light and dark themes, phone-first, WCAG 2.1 AA |

## 2. Features

Each screenshot cycles through **dark desktop → dark phone → light desktop → light phone**.

### Passengers

#### Home

<img src="docs/images/screens/home.webp" alt="Home page: quick actions, disruptions in effect, my tickets and followed lines" width="100%">

The home page has quick actions (find a line or stop, see disruptions, buy a ticket) and every disruption now in
effect. For a signed-in passenger it also shows their usable tickets and the lines they follow. Each block
reads its own backend, so if one backend is down only its block fails. The top bar holds the bell, with the
unread count, and the account menu: language, theme (light, dark or follow the system), System status, Settings,
Subscriptions and Sign out. On phones, the sections move to a bottom bar.

#### Lines, stops and timetables

<img src="docs/images/screens/lines.webp" alt="Lines tab: searchable table of lines with their disruption notes" width="100%">

<table>
  <tr>
    <td width="50%"><img src="docs/images/screens/line.webp" alt="A line: its stops in order, follow buttons and its timetable"></td>
    <td width="50%"><img src="docs/images/screens/stop.webp" alt="A stop: the lines serving it and its next departures"></td>
  </tr>
</table>

- **Lines and Stops tabs**: searchable tables that ignore case, accents and word order, with a short note
  (Delayed, Cancelled, Diverted) on whatever a disruption affects. Long lists show 15 items at a time.
- **A line** shows its stops in order and the timetable for any date, with that date's disruption notices. A
  signed-in passenger can follow it, or pause notifications for it.
- **A stop** shows the lines serving it and its next departures across all lines, live. Each departure shows its
  delay, a cancellation, or that the stop is not served and the alternative stop to use instead.
- **A trip** shows every stop with its scheduled and expected times.

#### Disruptions

<img src="docs/images/screens/disruptions.webp" alt="Disruptions: active and upcoming delays, cancellations and diversions with filters" width="100%">

Active and upcoming delays, cancellations and diversions. They can be filtered by line, stop, words, and a From
and To period where a day alone is enough and the times are optional.

#### Tickets and boarding

<table>
  <tr>
    <td width="50%"><img src="docs/images/screens/tickets.webp" alt="Buy tickets: the ticket catalogue with prices and conditions"></td>
    <td width="50%"><img src="docs/images/screens/my-tickets.webp" alt="My tickets: state, journeys left, validity and a Board button"></td>
  </tr>
</table>

- **Buy tickets.** Anyone can browse the catalogue (single journey, multi-journey, day passes). A passenger
  buys a ticket with a simulated payment ([ADR-009](docs/adr/009-simulated-ticket-payment.md)). Each purchase
  carries an idempotency key, so a timeout or a lost response can be retried and never charges twice.
- **My tickets** shows each ticket's state (issued, expired, exhausted), the journeys left and the validity
  window.
- **Board.** The passenger picks their line, the running trip and their stop. Ticketing accepts or rejects the
  validation, uses a journey, and counts the passenger in the trip's occupancy. If no trip is running yet, the
  screen checks again on its own.

#### Subscriptions and notifications

<table>
  <tr>
    <td width="50%"><img src="docs/images/screens/subscriptions.webp" alt="Subscriptions: followed lines and stops in a table, and notification preferences"></td>
    <td width="50%"><img src="docs/images/screens/notifications.webp" alt="Notifications: in-app history with unread ones highlighted"></td>
  </tr>
</table>

- Passengers **follow lines, stops and trips**, and can pause or remove each subscription.
- **Preferences** choose the kinds of change to hear about (delay, cancellation, diversion, schedule change).
  **Time windows** limit when notifications arrive.
- **Notifications are in-app** ([ADR-007](docs/adr/007-in-app-notifications-only.md)). They form a permanent
  history, and unread ones are highlighted. The read state lives on the server, so the bell's badge is right on
  every device.

#### Account and system status

<table>
  <tr>
    <td width="50%"><img src="docs/images/screens/account.webp" alt="Account: profile, name and password changes, and account deletion"></td>
    <td width="50%"><img src="docs/images/screens/status.webp" alt="System status: health of each backend"></td>
  </tr>
</table>

- **Account:** sign up (the password is typed twice), sign in, change the display name or password, and delete
  the account together with its personal data (GDPR, NFR-SEC-06).
- **Resilience:** each screen shows its own notice with a retry when the backend it needs is down (per-backend
  graceful degradation). The **System status** screen shows each backend's health.

### Staff

Staff get an **Operations** section with a grid of twelve screens. Lists are tables whose edit rows open under
the item. Every write answers in place, and failed writes offer a retry.

<table>
  <tr>
    <td width="50%"><img src="docs/images/screens/staff-lines.webp" alt="Staff lines: table of lines with their ends, stop count and actions"></td>
    <td width="50%"><img src="docs/images/screens/staff-schedules.webp" alt="Staff schedules: published schedules per line with days and priority"></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/screens/staff-trips.webp" alt="Staff trips: one line's trips of a day with their capacity"></td>
    <td width="50%"><img src="docs/images/screens/staff-disruptions.webp" alt="Staff disruptions: every disruption with its lines, window and status"></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/screens/staff-validations.webp" alt="Staff validations: filters, totals and the validation list"></td>
    <td width="50%"><img src="docs/images/screens/staff-activity.webp" alt="Past activity: trip counts and disruptions over a period"></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/screens/staff-audit.webp" alt="Audit trail: every staff change, newest first, with its saved result"></td>
    <td width="50%"><img src="docs/images/screens/staff-accounts.webp" alt="Staff accounts: create an account and see who has staff access"></td>
  </tr>
</table>

| Screen | What staff do there |
|---|---|
| **Stops, Lines** | Create, edit and retire stops (name and coordinates) and lines (code, name, ordered stops with travel times). Retiring something that is still in use is refused, with the reason. |
| **Schedules** | Draft a schedule (days of the week, a window, a priority, departures with their capacity), then publish it to generate trips or withdraw it. Overrides such as holidays win by priority. |
| **Trips** | See a line's trips for a day and change the capacity of one that has not started. |
| **Disruptions** | Register a delay, a cancellation (whole lines or chosen trips) or a diversion (stops not served, and the alternative to use). Preview the trips it covers, then update, resolve or withdraw it. |
| **Ticket types** | Create types and change their price, validity and journeys. Each change is a new revision, so past purchases keep their terms. |
| **Tickets, Validations** | Look up any ticket, and search validations by period, line, stop and type, with accepted and rejected totals. |
| **Occupancy, Past activity** | Follow a trip's occupancy over time, and see a period's trips, disruptions and validations. |
| **Audit trail** | Every staff change, newest first, with who made it, when, and the saved result. |
| **Staff accounts** | Create colleagues' staff accounts and see who has staff access. |

## 3. Architecture

```mermaid
flowchart LR
    browser(["Browser<br/>passenger · staff · visitor"])
    subgraph app ["Compose network: app"]
        web["web<br/>React SPA + nginx :8080"]
        core["core API :8000<br/>accounts · network · schedules<br/>trips · disruptions · audit"]
        coreworker["core-worker<br/>outbox relay · trip window<br/>purges · anonymisation"]
        ticketing["ticketing :8001<br/>catalogue · purchases · validation<br/>occupancy · trip read model"]
        notification["notification API :8002<br/>subscriptions · preferences<br/>notifications · read state"]
        notifworker["notification-worker<br/>matching · delivery"]
        coredb[("core_db")]
        ticketingdb[("ticketing_db")]
        notificationdb[("notification_db")]
    end
    subgraph broker ["Compose network: broker (internal)"]
        mq{{"RabbitMQ<br/>exchange core.events.v1"}}
    end
    browser --> web
    web -- "/api/core" --> core
    web -- "/api/ticketing" --> ticketing
    web -- "/api/notification" --> notification
    core --- coredb
    coreworker --- coredb
    ticketing --- ticketingdb
    notification --- notificationdb
    notifworker --- notificationdb
    coreworker -- "publish with confirms" --> mq
    mq -- "ticketing.core-events.v1" --> ticketing
    mq -- "notification.core-events.v1" --> notifworker
    ticketing -. "bounded trip backfill" .-> core
```

### Components

| Component | Owns | Talks to |
|---|---|---|
| **web** | The single-page app, served by nginx, which also proxies `/api/<service>` to each backend ([ADR-003](docs/adr/003-web-nginx-proxy-and-frontend-testing.md)). | Every backend over HTTP, with per-attempt timeouts and bounded retries on reads. |
| **core** | Accounts and sign-in, stops, lines, schedules, trips, disruptions and the audit trail. Issues RS256 access tokens. | Writes events to its outbox. `core-worker` publishes them. |
| **ticketing** | Ticket types and their revisions, purchases, tickets, validations, occupancy, and a read model of core's trips. | Consumes trip events. Calls core only for a bounded backfill of an unknown trip. |
| **notification** | Subscriptions, preferences, time windows, notifications and their read state. | Consumes core events. Keeps no copy of the network ([ADR-011](docs/adr/011-matching-from-event-relations.md)). |
| **rabbitmq** | The `core.events.v1` topic exchange, one durable queue per consumer, and dead-letter queues. | Sits on an internal network that publishes no port. Each client has its own least-privilege user ([ADR-016](docs/adr/016-broker-access-control.md)). |
| **observability** | Prometheus, Alertmanager, Grafana, Loki and Alloy ([ADR-014](docs/adr/014-observability-stack.md)). | Scrapes metrics and collects logs. Never in the request or event path. |

### Rules the design keeps

- **Database per service.** No service reads another's database. Each one has a migration user that changes the
  schema and an application user that can only read and write data.
- **Events, not calls.** Core publishes, the others react. The only synchronous backend-to-backend call is
  ticketing's bounded trip backfill (three 250 ms attempts).
- **Transactional outbox.** Core writes each event in the same transaction as the change. `core-worker` publishes
  in order with publisher confirms and keeps a failed event in place until it goes out.
- **Idempotent consumers.** Ticketing and notification record each `event_id` in the same transaction as its
  effect, so a redelivery is harmless. Failed messages are retried with backoff and then dead-lettered.
  Operators replay them with the `dlq-replay` tool.
- **Safe retries at the edge.** Purchases, validations, disruption registrations and ticket type creations take
  an `Idempotency-Key`. A retry with the same key answers with the first result.
- **Versioned contracts first.** Every API and event has a contract in [`contracts/`](contracts) before its
  producer or consumer is written. Event schemas carry a version (`core.stop.created-v2`), and contract tests
  check producers and consumers against them.
- **Traceability.** Every request and event carries a `correlation_id` that appears in each service's logs, and
  error responses return it (NFR-OBS-03).

### How a disruption reaches a passenger

```mermaid
sequenceDiagram
    actor Staff
    participant Core as core API
    participant Outbox as core_db outbox
    participant Worker as core-worker
    participant MQ as RabbitMQ
    participant NW as notification-worker
    participant T as ticketing
    actor Passenger
    Staff->>Core: POST /admin/disruptions (Idempotency-Key)
    Core->>Outbox: disruption + affected trips + events, one transaction
    Core-->>Staff: 201 Created
    Worker->>Outbox: lock oldest pending event
    Worker->>MQ: publish, wait for confirm
    Worker->>Outbox: mark published
    MQ->>NW: core.disruption.registered
    NW->>NW: match subscribers by line, stop, trip, preferences, time windows
    MQ->>T: core.trip.delayed / cancelled (trip snapshot)
    T->>T: update read model, dedupe by event_id
    Passenger->>NW: GET /notifications/unread-count (every 60 s)
    NW-->>Passenger: badge shows the new notification
```

### Security

- **Tokens.** Core signs RS256 access tokens that live 30 minutes. Ticketing and notification verify them with the
  public key, and every protected endpoint checks the role (`passenger` or `staff`)
  ([ADR-005](docs/adr/005-token-signing.md)).
- **Secrets per environment.** `make dev-keys` creates them locally, CI generates throwaway ones for each run, and
  production keeps them only in the VM's `.env` ([ADR-008](docs/adr/008-deployment-secrets.md)). Core refuses
  to start with a placeholder key, and the broker refuses placeholder passwords.
- **Staff accounts are never self-registered.** The first one comes from a bootstrap command. Further ones are
  created by staff, and each creation is audited. A passenger is never promoted to staff.
- **Personal data.** Deleting an account removes the account's personal data from core and publishes
  `core.account.deleted`. Notification then deletes the account's subscriptions, preferences, time windows and
  notifications. Ticketing never held a name or email: its purchases and validations refer to an opaque account
  ID and stay as history. Audit entries keep only an account ID, which is anonymised after two years
  ([data retention](docs/data-retention.md)).

## 4. Tech stack and repository layout

| Layer | Technology |
|---|---|
| Web | React 19, TypeScript 5.7, Vite 6, nginx. Tested with Vitest, Testing Library, Playwright 1.65 and axe-core |
| Backends | Python 3.12, Flask 3.1, psycopg 3, pika (RabbitMQ), yoyo-migrations |
| Data | PostgreSQL 17, one database per service |
| Messaging | RabbitMQ 4, declarative topology in [`infra/rabbitmq/definitions.json`](infra/rabbitmq/definitions.json) |
| Observability | Prometheus, Alertmanager, Grafana, Loki, Alloy |
| Delivery | Docker Compose, GitHub Actions, a self-hosted runner on the production VM |
| Process | OpenSpec, AI agents (Claude Code, Codex, Gemini CLI, GitHub Copilot), Ruff, pytest |

```text
.
├── core/                  Core service: accounts, network, schedules, trips, disruptions, audit, worker
├── ticketing/             Ticketing service: catalogue, purchases, validation, occupancy, trip read model
├── notification/          Notification service: subscriptions, preferences, matching, delivery, read state
├── web/                   React app, nginx config, unit tests (src/) and Playwright journeys (e2e/)
├── shared/platform_common Auth, database, logging, metrics and event helpers shared by the backends
├── contracts/             OpenAPI documents, event and payload JSON Schemas, the access-token schema
├── infra/                 Broker definitions, deploy checks, observability config, demo seed, dev keys
├── tests/                 Cross-component, contract, deployment-config, performance and system tests
├── testsupport/           Test fixtures and helpers
├── openspec/              Capability specs (specs/) and changes, active and archived (changes/)
├── docs/                  ADRs, service guides and runbooks, screenshots
├── requirements.md        The requirement catalogue (FR-*, NFR-*)
├── features.md            Features mapped to component issues and requirements
├── docker-compose.yml     The whole platform: services, migrations, broker, observability
└── Makefile               Test, lint, compose, key and seed shortcuts
```

## 5. Getting started

**You need** Docker with Compose v2, Python 3.12 with `openssl` (for the keys), `make`, and Node 22 or later for
work on the web app.

### Quick start

```sh
make dev-keys                                       # creates a git-ignored .env with a key pair and broker passwords
docker compose --env-file .env up --build -d        # the whole platform
```

Then create the first staff account, and seed the demo network if you want one. Set `STAFF_BOOTSTRAP_PASSWORD`
and the `DEMO_*` variables in `.env` first; the bootstrap reads them from the environment, so they never reach
your shell history.

```sh
set -a; . ./.env; set +a
docker compose --env-file .env run --rm -e STAFF_BOOTSTRAP_EMAIL -e STAFF_BOOTSTRAP_PASSWORD \
  core python -m core.accounts.bootstrap_staff
make demo-seed ARGS=--dry-run                       # prints the plan, writes nothing
make demo-seed                                      # 4 lines, 22 stops, ~9,000 trips, 3 ticket types, a demo passenger
```

| Address | What |
|---|---|
| <http://localhost:8080> | The web app |
| <http://localhost:8000>, `:8001`, `:8002` | core, ticketing and notification APIs. Each has `/health`, `/version` and `/metrics` |
| <http://localhost:3000> | Grafana (user `admin`, password from `GRAFANA_ADMIN_PASSWORD`). In production, <http://10.17.0.237:3000>, over the DEI VPN |

`make dev-keys` replaces the key pair on every run but only fills broker passwords that are missing, so rerun it
after a pull that adds variables. When `.env.example` gains a line, copy it into your `.env`; Compose names any
variable that is still missing. `docker compose --env-file .env down -v` throws away every database, broker and
observability volume.

### Makefile targets

| Target | Does |
|---|---|
| `make test` | Unit and contract tests (integration tests skip without their containers) |
| `make test-integration` | Starts throwaway PostgreSQL 17 and RabbitMQ 4, loads the broker definitions, runs the integration tests |
| `make test-system` | Starts a disposable stack, stops and restarts its broker and workers, checks the platform recovers, removes it |
| `make test-performance` | Seeds the nominal volume into the local stack and measures the consultation reads' p95 |
| `make lint` · `make validate` | Ruff on the Python code · `openspec validate --all --strict` |
| `make compose-up` · `make compose-down` | Start or stop the local stack |
| `make dev-keys` · `make demo-seed` | Local secrets · demo data through the public APIs |

For the web app on its own: `cd web && npm ci && npm run dev`. `npm test`, `npm run lint` and `npm run build`
are what CI runs.

### Migrations

Each backend's migrations are plain SQL files in `<component>/migrations/`, applied by
[yoyo](https://ollycope.com/software/yoyo/latest/) ([ADR-004](docs/adr/004-database-migrations.md)). They run in
one-off services (`core-migrate`, `ticketing-migrate`, `notification-migrate`) before each backend starts.

- **Numbering.** Every `NNN_name.sql` has a `NNN_name.rollback.sql`.
- **Compatibility.** A migration is additive and stays compatible with the previous release: add first, remove
  in a later release.
- **Immutable once merged.** A migration is never edited after it reaches `main`. Don't use `IF NOT EXISTS`.

```sh
docker compose --env-file .env ps -a core-migrate ticketing-migrate notification-migrate   # all exited 0?
docker compose --env-file .env run --rm core-migrate                                       # re-run one backend's
```

## 6. Testing and quality

Each test name carries the requirement it proves (`test_fr_val_06_duplicate_validation_counted_once`), so
`grep` goes from a requirement to its evidence. Tests inject time and never sleep.

| Level | What it covers | Where | Run |
|---|---|---|---|
| Unit | Services, rules, repositories with fakes | `*/tests/` | `make test` |
| Contract | Every API answer and event against its schema; event schema changes checked against `main` | `tests/`, `*/tests/` | `make test` |
| Integration | Real PostgreSQL and RabbitMQ: migrations, locking, outbox relay, routing, redelivery, DLQ replay | `*/tests/integration/`, `tests/integration/` | `make test-integration` |
| Web | Components and screens in jsdom, including failure states, retries and both languages | `web/src/**/*.test.tsx` | `npm test` |
| Accessibility | WCAG 2.1 AA contrast of every colour pair in both themes; axe on every screen | `web/src/theme/palette.test.ts`, `web/e2e/` | `npm test`, Playwright |
| End-to-end | Passenger, staff and accessibility journeys against a deployed stack; a smoke test on production | `web/e2e/` ([ADR-015](docs/adr/015-web-end-to-end-and-accessibility-testing.md)) | CI |
| System | Broker and consumer failure and recovery on a real Compose stack | `tests/system/` | `make test-system`, CI |
| Performance | Query plans of the consultation reads in CI; p95 timing on demand (NFR-PRF-01) | `core/tests/integration/`, `tests/performance/` | CI, `make test-performance` |
| Alert rules | Prometheus rules unit-tested | `infra/observability/` | `promtool test rules`, CI |

**Mutation runs.** Each change breaks its new logic on purpose and checks that a test fails. The mutations and
their results are recorded in the change's `review.md` (NFR-TST-09).

**Measuring consultation performance.** NFR-PRF-01 asks each consultation read to answer within 500 ms at p95,
with 20 lines of 25 stops, about 100k trips and 10 concurrent clients. `make test-performance` seeds that volume
into an empty local stack and fails if any p95 is above 200 ms (the web app's per-attempt timeout). Run it after
changing these reads, their SQL or core's indexes, and reset with `down -v` afterwards. Never point it at a
deployed environment.

**System tests** stop and restart the containers of a running stack. They check that queued events survive a
broker restart, that workers catch up after downtime, and that consultation, purchase and validation keep working
while the broker is down. They are skipped unless `SYSTEM_TEST_COMPOSE` names a disposable stack.
`make test-system` needs ports 8080, 8000-8002 and 3000 free; see
[broker-topology.md](docs/broker-topology.md#run-failure-and-recovery-tests).

## 7. CI/CD and deployment

```mermaid
flowchart LR
    pr(["Pull request<br/>or push to main"]) --> changes["Detect changed areas"]
    changes --> backend["Backend quality and tests<br/>Ruff · pytest · real PostgreSQL and RabbitMQ"]
    changes --> frontend["Frontend build and lint<br/>tsc · Vitest · Vite build"]
    changes --> openspec["OpenSpec governance<br/>validate --all --strict"]
    backend --> deploy["Container build and dev deployment<br/>compose up · health and version probes<br/>broker isolation · e2e journeys · system tests"]
    frontend --> deploy
    openspec --> deploy
    deploy -- "main only" --> prod["Deploy to production VM<br/>self-hosted runner · probes · smoke test<br/>automatic rollback"]
    pr -. "reviewer requested" .-> ai["AI PR review<br/>(reviewer's own agent)"]
```

- **Every pull request** builds every image, starts the whole stack on a clean runner with throwaway secrets,
  and probes it:
  - every `/health` and `/version`;
  - the broker's isolation and per-user permissions;
  - the Playwright journeys with axe;
  - the failure-and-recovery system tests.

  Any failure blocks the merge ([ADR-002](docs/adr/002-ci-cd-pipeline-and-deployment-strategy.md)). This runner
  is GitHub-hosted, not the self-hosted one NFR-CI-08 asks for: a deviation recorded in
  [ADR-018](docs/adr/018-development-runner.md).
- **Every push to `main`** is deployed to production automatically, with no manual step, by a self-hosted runner
  on the VM. The runner connects out to GitHub, so the VM needs no inbound access
  ([ADR-006](docs/adr/006-production-deployment.md)).
  - Images are tagged with the commit's short SHA.
  - The job waits for every service, worker and the broker definitions, checks that `/version` reports the
    deployed commit, and runs the production smoke test.
  - If a probe fails, it restores the last healthy commit and fails the run, so a broken commit is never left
    live. Deploys never overlap.
- **Production** is an Ubuntu 22.04 LTS VM with 4 CPUs, 8 GB of RAM and a 25 GB disk, hosted by the University
  of Coimbra's Department of Informatics Engineering (DEI), at `10.17.0.237`. That address is private: it is
  reachable only through DEI's VPN, with DEI credentials. The web app is at <http://10.17.0.237:8080> and Grafana
  at <http://10.17.0.237:3000>. The VM keeps the secrets only in `/opt/metroisjustabus/.env`.
- **A public address** could come later. The deploy would not change, since the runner only connects out, but the
  VM would first need HTTPS, and its backend and Grafana ports closed: they are open now because only the VPN
  reaches them.

## 8. Operations

### Observability

| Signal | Where | Notes |
|---|---|---|
| Request metrics | `GET /metrics` on each backend → Prometheus → Grafana *Services* dashboard | Requests and latency per route template, method and status ([service-operations.md](docs/service-operations.md)) |
| Broker metrics | `rabbitmq_prometheus` → Grafana *Broker* dashboard | Queue depth, consumers, dead letters, resource alarms |
| Alerts | Prometheus rules → Alertmanager → team email, through DEI's relay in production ([runbook](docs/broker-operations.md#production-deis-relay)) | `ServiceErrorRate`, `BrokerDown`, `BrokerResourceAlarm`, `QueueGrowing`, `ConsumerMissing`, `DeadLetteredMessages`. Each has a runbook entry |
| Logs | Alloy → Loki → Grafana, kept 7 days | Structured, with the `correlation_id` that joins one request across services and events |
| Health | `/health` (ready or not, with dependency checks), `/version` (version and commit) | Used by Compose healthchecks, deploy probes and the System status screen |

### Runbooks

- [Broker operations](docs/broker-operations.md): the dashboard, each alert, and inspecting, replaying or purging
  dead-lettered events with `dlq-replay`.
- [Broker topology](docs/broker-topology.md): users and permissions, the outbox relay, delivery guarantees, and
  running the real-broker tests.
- [Service operations](docs/service-operations.md): request metrics and the error-rate alert.
- [Ticketing](docs/ticketing.md): the data model, timeouts, and **reconciling an incomplete purchase** with
  `python -m ticketing.reconcile_purchase`.
- [Notification](docs/notification.md): matching, delivery, read state, configuration and retention.
- [Data retention](docs/data-retention.md): outbox purge and audit anonymisation.

### Background work

`core-worker` runs four tasks:
- **Outbox relay:** publishes pending events in order, retries with backoff, and warns after 60 s of lag.
- **`trip-window`:** generates each day's trips as it enters the rolling 7-day window
  ([ADR-017](docs/adr/017-rolling-trip-window.md)).
- **`outbox-purge`:** hourly, removes events published more than 7 days ago.
- **`audit-anonymise`:** daily.

`notification-worker` matches and delivers notifications. Ticketing's in-process workers keep its trip read
model and occupancy projection current. Further detail is in [ADR-013](docs/adr/013-core-background-worker.md).

### Demo data in any environment

`make demo-seed` creates the same fictional network in any environment, through the public APIs behind the web
proxy and never through a database:

- 22 stops and 4 lines, with interchanges and nearby stops that work as diversion alternatives;
- 30 days of weekday and weekend schedules, with one line running all night;
- three ticket types;
- a demo passenger who follows a line and a stop.

| Variable | Use |
|---|---|
| `DEMO_BASE_URL` | The web address, `http://localhost:8080` locally and on the VM |
| `STAFF_BOOTSTRAP_EMAIL`, `STAFF_BOOTSTRAP_PASSWORD` | The staff sign-in |
| `DEMO_PASSENGER_EMAIL`, `DEMO_PASSENGER_PASSWORD` | The demo passenger, registered by the seed |

<details>
<summary>How the seed behaves, and running it in production</summary>

- **Always dry-run first.** `ARGS=--dry-run` signs in, looks everything up and prints what it would create,
  publish or replace.
- **Safe to run again.** It finds what exists by name or code and creates nothing twice. A failed run stops at
  the first error and is simply run again; it never retries on its own.
- **One seed at a time.** Stop names are not unique, so two concurrent runs could duplicate stops.
- **Schedules end 30 days after the run.** Later runs warn about it, and staff publish successor schedules.
- **Output and exit codes.** The first line is the run's correlation ID. It exits 0 on success, 1 when a request
  fails (naming its method, path, status, `error.code` and `correlation_id`) and 2 when a variable is missing or
  still a `replace-with-` placeholder.
- **Removing seeded data.** Nothing is hard-deleted. Staff withdraw the schedules, deactivate the lines, stops and
  ticket types, and the demo passenger deletes their account.

In production, a team member with VM access runs it from the deploy checkout once the merge is deployed. First
they add `DEMO_BASE_URL` and the `DEMO_PASSENGER_*` variables to `/opt/metroisjustabus/.env`. During the run
they watch the broker dashboard, because publishing sends one `core.trip.scheduled` per trip.

```sh
cd /opt/metroisjustabus
git log -1 --format=%h                            # must be the deployed commit...
curl -s http://localhost:8080/api/core/version    # ...and match production's
make demo-seed ARGS=--dry-run
make demo-seed
```

</details>

## 9. API guide

The contracts are the reference: [core](contracts/openapi/core-v1.yaml),
[ticketing](contracts/openapi/ticketing-v1.yaml) and [notification](contracts/openapi/notification-v1.yaml), plus
the [event schemas](contracts/events). This chapter covers what the contracts don't: the rules behind the
answers, and worked examples.

The examples call core directly on `localhost:8000`. Through the web proxy, the same paths sit under
`localhost:8080/api/core`. Every error has the same envelope: `{"error": {"code", "message", "correlation_id"}}`.
`503 DEPENDENCY_UNAVAILABLE` always means the service's database (or broker) is down or too slow, and nothing
was changed.

### 9.1 Accounts and access tokens

| Method and path | Who | Does |
|---|---|---|
| `POST /api/v1/accounts` | anyone | Register a passenger |
| `POST /api/v1/sessions` | anyone | Sign in and receive an access token (30 min) |
| `GET`, `PATCH`, `DELETE /api/v1/accounts/me` | signed in | Read or rename the profile, or delete the account and its personal data |
| `POST /api/v1/accounts/me/password` | signed in | Change the password, giving the current one |
| `POST /api/v1/admin/accounts` | staff | Create a staff account |
| `GET /api/v1/admin/accounts?role=staff` | staff | List active staff accounts, oldest first |

- **The first staff account** comes from `core.accounts.bootstrap_staff` (see [Quick start](#quick-start)).
  Running it again changes nothing. It refuses an email that belongs to a passenger, because it never promotes
  an account.
- **Further staff accounts** are created by staff, on the Staff accounts screen or through the API. An email that
  any account already has answers `409 EMAIL_ALREADY_REGISTERED`. A retry after a lost response does too, so check
  the list. Share the initial password out of band; the new colleague then changes it under Settings.
- **Key checks.** Core checks its signing key at startup. A missing key, or one that is not RSA of at least 2048
  bits, makes it exit with an error naming `JWT_PRIVATE_KEY` without printing the value.
- **Key rotation.** To rotate the key in production, run `python infra/dev_keys.py /opt/metroisjustabus/.env` on
  the VM and redeploy. Existing tokens stop verifying and users sign in again.

### 9.2 Network: stops and lines

Every endpoint needs a staff token: without one it answers `401 AUTHENTICATION_REQUIRED`, and for a passenger
`403 FORBIDDEN`.

| Method and path | Does |
|---|---|
| `GET /api/v1/admin/stops?status=` | Every stop by name, deactivated ones included |
| `POST /api/v1/admin/stops` | Create a stop from `name`, `latitude`, `longitude` |
| `PATCH /api/v1/admin/stops/{stop_id}` | Change the name or coordinates |
| `POST /api/v1/admin/stops/{stop_id}/deactivation` | Retire a stop |
| `GET /api/v1/admin/lines?status=` | Every line by code, with its stop sequence |
| `POST /api/v1/admin/lines` | Create a line from `code`, `name` and `stops` (2 or more) |
| `PATCH /api/v1/admin/lines/{line_id}` | Change the name, or the stops with their travel times |
| `POST /api/v1/admin/lines/{line_id}/deactivation` | Retire a line |

- **Codes.** A line code is unique regardless of case (`409 LINE_CODE_TAKEN`) and fixed at creation, so past
  trips and tickets keep the code they ran under. To renumber, create a new line, move its schedules, and retire
  the old one.
- **Stop sequences.** A line's `stops` are `{"stop_id", "travel_minutes"}` in order, where `travel_minutes`
  counts from the first stop: `0` for it, never decreasing, at most `1440`.
  - Circular and out-and-back lines are fine, but the same stop may not appear twice in a row.
  - Every stop must be active (`422 STOP_NOT_ACTIVE`).
  - Changing the stops or travel times recomputes every trip of the line that has not started, in the same
    request. A rename recomputes nothing.
- **Retiring is permanent**, and a retired stop or line can't be changed. For a temporary closure, register a
  diversion instead.
  - `422 STOP_IN_USE`: a line, a scheduled trip or an open diversion still uses the stop.
  - `422 LINE_IN_USE`: a trip of the line has not finished. Withdraw its schedules first.
- **`409 CONCURRENT_CHANGE`.** Another staff member held the same item for longer than the 100 ms lock timeout.
  Nothing changed; send the request again.
- **Events.** Every change writes one `core.stop.*` or `core.line.*` event. A request that changes nothing
  writes none.

<details>
<summary>Worked example: build, edit and retire a line</summary>

```sh
set -a; . ./.env; set +a
TOKEN=$(curl -s localhost:8000/api/v1/sessions -H 'Content-Type: application/json' \
  -d "{\"email\": \"$STAFF_BOOTSTRAP_EMAIL\", \"password\": \"$STAFF_BOOTSTRAP_PASSWORD\"}" | jq -r .access_token)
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
        {\"stop_id\": \"$C\", \"travel_minutes\": 15}]}" | jq -r .line_id)

curl -s -X PATCH localhost:8000/api/v1/admin/stops/$B -H "$AUTH" \
  -H 'Content-Type: application/json' -d '{"name": "Cais do Sodré (Terminal)"}'
curl -s -X PATCH localhost:8000/api/v1/admin/lines/$LINE -H "$AUTH" -H 'Content-Type: application/json' \
  -d "{\"stops\": [{\"stop_id\": \"$A\", \"travel_minutes\": 0}, {\"stop_id\": \"$B\", \"travel_minutes\": 6}]}"
curl -s -X POST localhost:8000/api/v1/admin/stops/$C/deactivation -H "$AUTH"
curl -s -X POST localhost:8000/api/v1/admin/stops/$A/deactivation -H "$AUTH"    # STOP_IN_USE
curl -s -X POST localhost:8000/api/v1/admin/lines/$LINE/deactivation -H "$AUTH"
```

</details>

### 9.3 Schedules and trips

A schedule belongs to one line. It has:
- a name;
- the ISO days of the week it applies on (`1` Monday to `7` Sunday);
- a window from `valid_from` to `valid_to`;
- a `priority` (`0` for the base schedule);
- template trips, each a `departure` (`00:00` to `23:59`) and a `capacity`.

Stop times are never typed in: each one is the departure plus the stop's `travel_minutes`. Times may pass
midnight, so a `23:30` run reaches a stop 40 minutes on at `24:10`.

| Method and path | Does |
|---|---|
| `GET /api/v1/admin/schedules?line_id=` | Every schedule, of every status |
| `POST /api/v1/admin/schedules` | Create a draft with its template trips |
| `GET /api/v1/admin/schedules/{schedule_id}` | A schedule and its template trips with stop times |
| `POST /api/v1/admin/schedules/{schedule_id}/publication` | Publish a draft and generate its trips |
| `POST /api/v1/admin/schedules/{schedule_id}/withdrawal` | Withdraw a schedule and its trips that have not started |
| `PUT /api/v1/admin/trips/{trip_id}/capacity` | Set the capacity of one trip that has not started |

- **Lifecycle:** `draft` → `published` → `withdrawn`. Drafts are not edited; to change one, withdraw it and create
  another.
- **Publishing generates trips over a rolling 7-day window.** Days and runs already past are skipped, and
  `core-worker` adds each later day as it enters the window ([ADR-017](docs/adr/017-rolling-trip-window.md)).
  `GET /api/v1/trips?include_projected=true` also lists the trips not stored yet.
- **Overrides stack by priority.**
  - On each day, the published schedule with the highest priority wins, for example base `0`, holiday `1`,
    special event `2`.
  - Publishing an override withdraws the other schedules' trips on its days. Withdrawing it brings them back.
  - The same priority on a shared day is `409 SCHEDULE_CONFLICT`.
- **Started trips never change.** Once its first stop's time has passed, a trip is unaffected by overrides, line
  edits or capacity changes (`422 TRIP_STATE_INVALID`).
- **Other errors.**
  - `422 INVALID_SCHEDULE`: the window is backwards, longer than 366 days, or wholly in the past at publication.
  - `422 SCHEDULE_STATE_INVALID`: the schedule is withdrawn.
  - `422 LINE_NOT_ACTIVE`: the line is retired.

<details>
<summary>Worked example: a base schedule, a holiday override, and a slower stop</summary>

In the same shell as the network example (it uses `AUTH` and `stop`):

```sh
X=$(stop "Restauradores" 38.715 -9.1415); Y=$(stop "Marquês de Pombal" 38.7253 -9.1500)
Z=$(stop "Colégio Militar" 38.7531 -9.1888)
LINE728=$(curl -s localhost:8000/api/v1/admin/lines -H "$AUTH" -H 'Content-Type: application/json' \
  -d "{\"code\": \"728\", \"name\": \"Restauradores - Colégio Militar\", \"stops\": [
        {\"stop_id\": \"$X\", \"travel_minutes\": 0}, {\"stop_id\": \"$Y\", \"travel_minutes\": 40},
        {\"stop_id\": \"$Z\", \"travel_minutes\": 75}]}" | jq -r .line_id)
TODAY=$(jq -nr 'now | strftime("%Y-%m-%d")'); TOMORROW=$(jq -nr 'now + 86400 | strftime("%Y-%m-%d")')
LAST=$(jq -nr 'now + 13 * 86400 | strftime("%Y-%m-%d")')
schedule() {  # name, priority, from, to, trips
  curl -s localhost:8000/api/v1/admin/schedules -H "$AUTH" -H 'Content-Type: application/json' \
    -d "{\"line_id\": \"$LINE728\", \"name\": \"$1\", \"days_of_week\": [1, 2, 3, 4, 5, 6, 7],
         \"priority\": $2, \"valid_from\": \"$3\", \"valid_to\": \"$4\", \"trips\": $5}" | jq -r .schedule_id
}
BASE=$(schedule "Line 728 every day" 0 "$TODAY" "$LAST" \
  '[{"departure": "07:15", "capacity": 80}, {"departure": "23:30", "capacity": 40}]')
curl -s -X POST localhost:8000/api/v1/admin/schedules/$BASE/publication -H "$AUTH"

tomorrow() {
  curl -s "localhost:8000/api/v1/trips?line_id=$LINE728&service_day_from=$TOMORROW&service_day_to=$TOMORROW" \
    | jq -c '[.items[] | [.stops[0].local_time, .status]] | sort'
}
HOLIDAY=$(schedule "Holiday" 1 "$TOMORROW" "$TOMORROW" '[{"departure": "09:00", "capacity": 60}]')
curl -s -X POST localhost:8000/api/v1/admin/schedules/$HOLIDAY/publication -H "$AUTH"
tomorrow   # [["07:15","withdrawn"],["09:00","scheduled"],["23:30","withdrawn"]]
curl -s -X POST localhost:8000/api/v1/admin/schedules/$HOLIDAY/withdrawal -H "$AUTH"
tomorrow   # [["07:15","scheduled"],["09:00","withdrawn"],["23:30","scheduled"]]

curl -s -X PATCH localhost:8000/api/v1/admin/lines/$LINE728 -H "$AUTH" -H 'Content-Type: application/json' \
  -d "{\"stops\": [{\"stop_id\": \"$X\", \"travel_minutes\": 0},
        {\"stop_id\": \"$Y\", \"travel_minutes\": 45}, {\"stop_id\": \"$Z\", \"travel_minutes\": 75}]}"
# every trip that has not started now reaches Marquês de Pombal at 08:00 or 24:15
```

</details>

### 9.4 Disruptions

| Method and path | Does |
|---|---|
| `POST /api/v1/admin/disruptions` | Register a disruption and apply it to its trips |
| `POST /api/v1/admin/disruptions/preview` | The lines, stops and trips it would cover, without saving |
| `PATCH /api/v1/admin/disruptions/{disruption_id}` | Change `description`, `ends_at` or `delay_minutes` |
| `POST /api/v1/admin/disruptions/{disruption_id}/resolution` | End it now and keep it as history |
| `POST /api/v1/admin/disruptions/{disruption_id}/withdrawal` | Take it back, as if it had never applied |
| `GET /api/v1/admin/disruptions`, `.../{disruption_id}` | Every disruption in any status, newest first, with filters and cursor paging |
| `GET /api/v1/disruptions?line_id=&stop_id=` | Public: active and planned disruptions |

**Types and scopes.**
- **Delay:** one trip in `trip_ids`, with `delay_minutes` and `delay_from_sequence` (the first late stop).
- **Cancellation:** either `line_ids` (the lines' trips in the window) or `trip_ids`, never both.
- **Diversion:** `line_ids` and `stops`. Each stop is `{"stop_id", "alternative_stop_id"}`: a stop that is not
  served, and optionally the active stop to use instead.

**How core applies them.**
- **Window and status.** The window runs from `starts_at` to the earlier of `ends_at` and the resolution. The
  status is derived from it: `planned`, `active`, `resolved` or `withdrawn`.
- **Matching.** Trips are matched by their scheduled times, never the delayed ones, so a late bus doesn't drift
  in or out of a cancellation.
- **The past is never rewritten.** A passed stop keeps its times, and a finished trip never changes.
- **Disruptions combine.** Two delays on one trip add up. A cancellation keeps the delay underneath it. When two
  diversions name the same stop, the latest one wins until it ends.
- **Later trips are covered too.** Trips generated afterwards get every open disruption that covers them.
- **A cancelled trip that comes back** takes its line's current stops, unless its schedule no longer wins that
  day.

**Changing one.** `PATCH` replaces the delay minutes or moves `ends_at`. The type and scope are fixed, so
withdraw and register again to change them. **Resolve** a disruption that ends early; **withdraw** one registered
by mistake.

**Retries.** Send a fresh UUID as `Idempotency-Key` with each registration, and the same one when you retry it.
A reused key with another body is `409 IDEMPOTENCY_CONFLICT`.

**Errors.**
- `422 INVALID_DISRUPTION_SCOPE`: the scope doesn't fit the type or the network.
- `422 DISRUPTION_CLOSED`: the disruption is already resolved or withdrawn.
- `404 DISRUPTION_NOT_FOUND`: no disruption with that ID.
- `409 CONCURRENT_CHANGE`: another write held the same item; retry with the same key.

**Events.** Each operation writes a `core.disruption.*` event and one `core.trip.*` event per trip it changes,
with the disruption as `cause_disruption_id`.

<details>
<summary>Worked example: preview, register, retry and withdraw a cancellation</summary>

```sh
KEY=$(python3 -c 'import uuid; print(uuid.uuid4())')
CANCEL="{\"type\": \"cancellation\", \"description\": \"Line 728 does not run tomorrow morning.\",
  \"starts_at\": \"${TOMORROW}T05:00:00Z\", \"ends_at\": \"${TOMORROW}T11:00:00Z\", \"line_ids\": [\"$LINE728\"]}"
curl -s localhost:8000/api/v1/admin/disruptions/preview -H "$AUTH" -H 'Content-Type: application/json' \
  -d "$CANCEL" | jq '.trip_ids | length'   # 1, the 07:15 run
register() {
  curl -s localhost:8000/api/v1/admin/disruptions -H "$AUTH" -H "Idempotency-Key: $KEY" \
    -H 'Content-Type: application/json' -d "$CANCEL" | jq -r .disruption_id
}
DISRUPTION=$(register)
register   # the same id: the retry changed nothing
curl -s -X POST localhost:8000/api/v1/admin/disruptions/$DISRUPTION/withdrawal -H "$AUTH" | jq -r .status
```

The list's filters are optional and combine:
- `status`;
- `line_id` and `stop_id`, where a stop also matches a line-wide disruption of a line serving it;
- `from` and `until`, UTC instants with `until` excluded.

Pages hold up to `limit` items (1 to 500, default 100). Pass `next_cursor` back as `cursor` until it is `null`.

</details>

### 9.5 Audit trail

Core records every staff change it commits, in the same transaction as the change. If the entry can't be
written, nothing is stored (`503`).

| Recorded | Not recorded |
|---|---|
| Stops and lines: create, update, deactivate. Schedules: create, publish, withdraw. Trips: capacity. Disruptions: register, update, resolve, withdraw. Staff accounts: create. | Requests that change nothing, retries with the same key, rejected requests, previews, reads, sign-ins, passenger actions. |

An entry holds:
- the staff account ID;
- the entity type and ID;
- the action;
- the request's `correlation_id`, which joins it to the events it wrote;
- the UTC instant;
- the answered body as `snapshot`. For staff accounts this is only `account_id`, `role` and `created_at`.

Entries are append-only: the database refuses `UPDATE` and `DELETE` from core's application user. The actor is
set to `null` after two years.

`GET /api/v1/admin/audit-entries` reads the trail newest first, with optional `from`, `until`, `entity_type`,
`entity_id` and `actor_account_id` filters and cursor paging. Write `+` as `%2B` in an offset.

### 9.6 Passenger consultation

These reads need no token, and any `Authorization` header sent with them is ignored:

| Method and path | Answers |
|---|---|
| `GET /api/v1/lines`, `/api/v1/lines/{line_id}` | Active lines; a line with its stops and `travel_minutes` |
| `GET /api/v1/stops?name=`, `/api/v1/stops/{stop_id}` | Active stops, by name substring; a stop with the lines serving it |
| `GET /api/v1/lines/{line_id}/timetable?date=` | What is planned: the winning schedule's trips that day, and the disruption notices |
| `GET /api/v1/stops/{stop_id}/departures?from=&limit=` | What is running: the next departures across all lines, with delays, cancellations and stops not served |
| `GET /api/v1/trips`, `/api/v1/trips/{trip_id}` | Trip snapshots with every stop's scheduled and expected time |
| `GET /api/v1/disruptions?line_id=&stop_id=` | Active and planned disruptions |

- **Retired lines and stops** stay readable by ID, with `status: deactivated`, because history links to them.
  They are never listed.
- **Stop search** ignores case, and treats `%` and `_` as ordinary characters, not wildcards.
- **Times after midnight** read `24:35`. A daylight-saving day shows the same local times as any other.

### 9.7 Tickets, validation and occupancy (ticketing)

| Method and path | Who | Does |
|---|---|---|
| `GET /api/v1/ticket-types`, `.../{ticket_type_id}` | anyone | The active catalogue |
| `GET`, `POST /api/v1/admin/ticket-types`, `PUT .../{ticket_type_id}` | staff | Manage types. Each change of terms adds a revision; `active: false` retires a type |
| `POST /api/v1/purchases` | passenger | Buy a ticket (`Idempotency-Key`, simulated payment) |
| `GET /api/v1/tickets`, `.../{ticket_id}` | passenger | Their own tickets with their effective state |
| `POST /api/v1/validations` | passenger | Board a running trip at a stop; uses one journey |
| `GET /api/v1/admin/tickets`, `.../{ticket_id}` | staff | Search tickets across accounts |
| `GET /api/v1/admin/validations` | staff | Validation history with totals |
| `GET /api/v1/trips/{trip_id}/occupancy` | anyone | Current estimate, capacity and seats available |
| `GET /api/v1/admin/trips/{trip_id}/occupancy` | staff | Occupancy observations over time |

- **Purchase outcomes.** `TICKETING_PAYMENT_MODE=approve` (the default) or `decline` switches the simulated
  payment. A decline is `422 PAYMENT_DECLINED`.
- **Retrying a purchase.**
  - A retry with the same key replays the first outcome, even after a restart or a price change.
  - A purchase stuck incomplete answers `503 PURCHASE_RECONCILIATION_REQUIRED` until an operator reconciles it
    ([runbook](docs/ticketing.md#reconcile-an-incomplete-purchase)).

Details: [docs/ticketing.md](docs/ticketing.md).

### 9.8 Subscriptions and notifications (notification)

Every operation needs a passenger token and acts on the token's own account.

| Method and path | Does |
|---|---|
| `GET`, `POST /api/v1/subscriptions`; `PATCH`, `DELETE .../{subscription_id}` | Follow a line, stop or trip; pause, resume or remove it |
| `GET`, `PUT /api/v1/notification-preferences` | The event types to hear about (all four by default) |
| `GET`, `PUT /api/v1/notification-preferences/time-windows` | When to receive notifications (any time by default) |
| `GET /api/v1/notifications`, `.../{notification_id}` | The notification history, newest first |
| `GET /api/v1/notifications/unread-count` | The badge count |
| `POST /api/v1/notifications/read`, `.../{notification_id}/read` | Mark everything up to an instant, or one notification, read |

Details: [docs/notification.md](docs/notification.md).

## 10. How we work

```mermaid
flowchart LR
    req["requirements.md<br/>FR- / NFR- IDs"] --> issue["Feature issue<br/>(features.md)"]
    issue --> propose["OpenSpec change<br/>proposal · design · spec deltas · tasks"]
    propose --> apply["Implement<br/>code · contracts · tests"]
    apply --> review["review.md<br/>PASS / DEFERRED per claim,<br/>from fresh command output"]
    review --> pr["Pull request<br/>template + AI usage"]
    pr --> checks["CI + AI review"]
    checks --> human["Human approval<br/>(not the author)"]
    human --> archive["Archive the change<br/>specs updated"]
    archive --> merge["Squash-merge to main<br/>→ production"]
```

**Spec-driven changes.** Work that adds behaviour, an endpoint, an event or a component starts as an OpenSpec
change under [`openspec/changes/`](openspec/changes), with four parts:
- **`proposal.md`**: why, what changes, and the requirement IDs with their priorities.
- **`design.md`**: the decisions, numbered `TD-001`..., each with its rationale and the alternatives considered.
- **Spec deltas**: requirements with scenarios.
- **`tasks.md`**: each task names the test or command that proves it.

Before review, the change gets a `review.md` with a PASS or DEFERRED verdict per claim, taken from fresh command
output, and a follow-up for every deferral. The change is archived as the PR's last commit, so the specs in
[`openspec/specs/`](openspec/specs) and the code reach `main` together. The project rules every change follows
are in [`openspec/config.yaml`](openspec/config.yaml).

**AI-assisted, human-approved.**
- **Agents draft.** Claude Code, Codex, Gemini CLI and GitHub Copilot draft the specs, code, tests and evidence.
  OpenSpec's skills and prompts for them are in [`.github/`](.github).
- **Every PR records its AI usage.** The [PR template](.github/pull_request_template.md) asks for the agents and
  models used, the tasks delegated, the human interventions, and the validation failures and rework.
- **An AI reviewer per teammate.** Requesting a teammate's review starts the
  [AI PR review](.github/workflows/ai-pr-review.yml) workflow. It runs that teammate's own agent
  ([`ai-reviewers.json`](.github/ai-reviewers.json)) on the shared [review prompt](.github/review-prompt.md) and
  posts a draft review. The review checks correctness, the project rules and the OpenSpec documents.
- **Humans approve.** No agent approves or merges. A PR needs green CI and an approval from someone who is not
  its author, plus the owner of every component whose interface it changes.

**Conventions.**
- **Branches:** `<type>/<change-name>`.
- **Commits:** `<type>(<scope>): <summary>` with a `Refs:` footer, for example
  `Refs: FR-VAL-06, add-ticket-validation/2.1`. Types are `feat`, `fix`, `spec`, `test`, `refactor`, `docs`, `ci`
  and `chore`; scopes are `web`, `core`, `ticketing`, `notification`, `infra` and `spec`.
- **Merges:** squash-merge to `main`.
- **Decisions:** project-wide decisions are ADRs in [`docs/adr/`](docs/adr); change-level ones are `TD-` entries
  in the change's `design.md`.

## 11. Team and ownership

Each component has an owner, who must approve any change to its interfaces.

| Member | GitHub | Owns | Also led |
|---|---|---|---|
| Amílcar Miranda | [@amilcarcmiranda](https://github.com/amilcarcmiranda) | **Message broker** ([#25](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/25)) | The observability stack, broker access control (ADR-014, 016), production deployment hardening, and the failure-recovery system tests |
| Daniel Ferreira | [@dragondann](https://github.com/dragondann) | **Core** ([#21](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/21)) | Migrations, token signing, the decision to deliver notifications in-app only, the AI PR review workflow, the core worker, the rolling trip window (ADR-004, 005, 007, 013, 017), and the demo seed |
| João Afonso Simões | [@JSimoes04](https://github.com/JSimoes04) | **Notification** ([#22](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/22)) | Matching from event relations (ADR-011), the event contracts, and most of the specs and cross-component tests |
| Rodrigo Luís | [@RodrigoRLuis](https://github.com/RodrigoRLuis) | **Web app** ([#20](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/20)) | The platform foundation, CI/CD, the web proxy, e2e and accessibility testing (ADR-001, 002, 003, 015), team coordination, the AI PR review workflow, the production VM setup and maintenance and the design and logo |
| Simão Campanudo | [@simaocampanudo](https://github.com/simaocampanudo) | **Ticketing** ([#24](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/24)) | Simulated payment, staff ticket and validation consultation (ADR-009, 010, 012), and purchase reconciliation |

Contracts, specs, CI and documentation are shared: every member has commits in [`contracts/`](contracts),
[`openspec/`](openspec), [`.github/`](.github) and [`docs/`](docs). `git log -- <path>` or `git blame` shows who
wrote what, and every PR's AI usage section shows how.

## 12. Documentation map

| Document | What it holds |
|---|---|
| [`requirements.md`](requirements.md) | Every requirement with its ID and MoSCoW priority: the source of truth |
| [`features.md`](features.md) | Features per component, their issues and requirement IDs |
| [`openspec/specs/`](openspec/specs) | Current behaviour per capability, as requirements and scenarios |
| [`openspec/changes/archive/`](openspec/changes/archive) | Every delivered change with its proposal, design, tasks and review evidence |
| [`docs/adr/`](docs/adr) | Architecture decision records 001-018 |
| [`contracts/`](contracts) | OpenAPI documents, event schemas, payload schemas, the access token |
| [`docs/ticketing.md`](docs/ticketing.md), [`docs/notification.md`](docs/notification.md) | Service guides: APIs, data model, timeouts, retention, tests |
| [`docs/broker-topology.md`](docs/broker-topology.md), [`docs/broker-operations.md`](docs/broker-operations.md) | Broker design, guarantees and runbook |
| [`docs/service-operations.md`](docs/service-operations.md), [`docs/data-retention.md`](docs/data-retention.md) | Metrics and alerts; retention jobs |
| [`.github/pull_request_template.md`](.github/pull_request_template.md), [`.github/review-prompt.md`](.github/review-prompt.md) | What a PR must state; what the AI reviewer checks |

## 13. Known limitations

- **Payments are simulated** ([ADR-009](docs/adr/009-simulated-ticket-payment.md)), and **notifications are
  in-app only** ([ADR-007](docs/adr/007-in-app-notifications-only.md)): no card processor, email or push.
- **A diverted trip has no time at its alternative stop.** Core stores none, so the trip appears at its own stop,
  marked not served, and names the alternative.
- **Lists are sent whole.** The web app pages and searches them in the browser. That is fine for tens or hundreds
  of items, but there is no server-side paging outside the staff histories.
- **Trips that had already departed when a schedule was published are never generated**, and the publish dialog
  says so.
- **Correlation IDs are shown to everyone** in error messages. They help support, but mean nothing to passengers.
- **Open follow-ups** are listed in each change's `review.md` and as GitHub issues, for example
  [#148](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/148) (the production demo seed).
