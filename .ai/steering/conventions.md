# Conventions - MetroIsJustABus

The patterns beyond the linter. Languages, frameworks and tools are in `tech-stack.md`.
If this file conflicts with an approved spec, stop and ask which one to update.

## Code Style

- English for code, comments, commits and specs. User-facing text is English (Portuguese optional),
  kept in translation files, never hard-coded.
- Use the domain words: line, stop, schedule, trip, disruption (delay, cancellation, diversion), ticket,
  ticket type, journey, validation, occupancy, capacity, subscription, notification, passenger, staff.
  A *trip* is one scheduled run of a bus; a *journey* is one ride counted on a ticket. No other synonyms
  (`route`, `alert`).
- Errors use one shape in every component:
  `{ "error": { "code": "TICKET_ALREADY_VALIDATED", "message": "...", "correlation_id": "..." } }`
  Clients branch on `code`, never on `message`.
- Status codes: 400 validation, 401 no auth, 403 no permission, 404 not found,
  409 duplicate/conflict, 422 business rule, 503 dependency down.
- Comments explain why, not what.

## Architecture Patterns

- **Components:** each component owns its data; no component reads another's database.
  They talk only through the interfaces in the repo-root `contracts/` folder (OpenAPI for HTTP, JSON Schema for events).
- **Inside a component:** thin handler (validate all input, auth, map response) → service (business rules,
  no HTTP, no SQL) → repository (persistence only).
- **HTTP APIs:** `/api/v1/{resource}`, plural kebab-case (`/api/v1/ticket-types`). Staff routes
  under `/api/v1/admin/`. Breaking change means a new version.
- **Events:** named `<component>.<entity>.<past-verb>`: the producing component (see `<scope>` below),
  a domain word from Code Style, and what happened (`created`, `cancelled`, `validated`), e.g. `core.trip.cancelled`.
  Every event has an envelope of `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`,
  `correlation_id`, `data`. Adding an optional field keeps the version; any other change bumps `event_version`.
- **Event delivery** is at-least-once and may arrive out of order: consumers deduplicate on `event_id` and
  use `occurred_at` to ignore stale updates. Events are written to an outbox table in the same transaction
  as the state change and published from there, so a committed change never loses its event.
- **Calls that create effects** (buy ticket, validate ticket, send notification) take an
  `Idempotency-Key`; repeating the key returns the first result.
- **Every outgoing call has a timeout and bounded retries**, sized so the whole request fits its NFR target.
  Retry only idempotent calls.
  | Call | Timeout per attempt | Retries (backoff) | Worst case | Target |
  |------|---------------------|-------------------|------------|--------|
  | Consultation (lines, stops, schedules) | 200 ms | 1 (50 ms) | 450 ms | NFR-PRF-01: 500 ms |
  | Validation decision | 250 ms | 2 (50, 100 ms) | 900 ms | NFR-PRF-02: 1 s |
  | Notification delivery (async) | 2 s | 4 (1, 2, 4, 8 s) | ~25 s | NFR-PRF-03: 60 s |
- **Configuration** comes from environment variables. Real values live in a git-ignored `.env`;
  the committed `.env.example` lists every variable with a dummy value.
- **Every component** exposes `GET /health` (up and ready) and `GET /version` (version and git commit).
- **Logs** are JSON lines with `timestamp`, `level`, `component`, `correlation_id`, `message`.
  The `correlation_id` comes from the `X-Correlation-Id` header (created at the edge if missing) and is passed
  on to every call and event.

## Data Rules

- Concurrent updates to a ticket or a trip's occupancy use a database constraint or optimistic locking,
  never read-modify-write without a guard.
- Validation records are append-only; corrections are new records.
- Migrations are versioned, never edited after they reach `main`, and compatible with the previous release
  (add first, remove in a later release).

## Naming Conventions

| Item | Convention | Example |
|------|------------|---------|
| Spec folders | `NNN-kebab-name`, number = highest in `specs/` + 1 | `003-ticket-validation` |
| Database tables / columns | plural `snake_case` / `snake_case` | `ticket_validations.validated_at` |
| JSON fields | `snake_case` | `trip_id` |
| IDs | random UUIDs (never sequential, so ticket IDs can't be guessed) | `"ticket_id": "9b2f..."` |
| Error codes | `UPPER_SNAKE_CASE` | `TICKET_EXPIRED` |
| Instants | UTC, ISO 8601; shown in `Europe/Lisbon` only in the UI | `2026-10-19T14:05:00Z` |
| Schedule times | service day + local time, may pass 24:00 for trips after midnight | `2026-10-19` + `24:35` |
| Money | integer cents + currency | `{"amount": 160, "currency": "EUR"}` |
| Tests | contain the requirement ID they verify | `test_fr_val_06_duplicate_validation_counted_once` |
| Images / artifacts | tagged with the git commit SHA | `ticketing:3f9c2ab` |

## Testing Rules

- Unit tests for services; integration tests per component against real containers;
  contract tests for every API and event between components; end-to-end tests on the deployed system.
- Every FR has at least one acceptance test carrying its ID. Every unwanted-behaviour requirement
  (EARS `IF <condition>, THE SYSTEM SHALL ...`) has a failure test: dependency down, timeout,
  duplicate message, restart.
- No sleeping or real clocks in tests; inject time.
- A task closes only with fresh evidence, written in `review.md` as: Claim (what works), Command (what you ran),
  Exit code, Verdict (`PASS`/`FAIL`).

## Accessibility Rules

- The passenger web app works on a phone screen first.
- Basic WCAG 2.1 AA: keyboard navigation, labels on form fields, sufficient contrast.
- Disruptions are highlighted wherever an affected line, stop or trip is shown.

## Security / Privacy Rules

- Every service checks the JWT and the role (`passenger` or `staff`) itself, before business logic.
- No secrets in git; they are injected at deployment. No tokens, passwords or personal data in logs.

## Workflow Rules

- A change needs a spec when it adds behaviour, an endpoint, an event or a component.
  Bug fixes, refactors and CI tweaks do not; they reference the FR they touch.
- `.status` holds one token: `requirements:draft|approved`, `design:draft|approved`,
  `tasks:draft|approved`, `implementation:in-progress|done`, `review:done`.
  Each gate is a PR: the author sets `*:draft`, a reviewer who is not the author flips it to `*:approved`.
  No code before `tasks:approved`.
- Interface changes need approval from the owner of every component they touch.
- A PR merges only with green CI (build, tests, quality checks) and one approval.
- Branch: `<type>/<NNN>-<name>`, e.g. `feat/003-ticket-validation`; `<type>` as for commits below, `<NNN>` the spec number,
  `<name>` a short kebab-case name (drop `<NNN>-` when there is no spec).
- Commit: `<type>(<scope>): <summary>`, e.g. `fix(ticketing): reject second validation in window`,
  with a `Refs: FR-VAL-06, 003/T2.1` footer. Squash-merge to `main`.
  - `<type>`: `feat` new behaviour · `fix` bug fix · `spec` spec or steering files · `test` tests only ·
    `refactor` no behaviour change · `docs` other docs · `ci` pipeline · `chore` anything else.
  - `<scope>`: the component (`core`, `ticketing`, `notification`, `web`, `simulator`, `infra`) or `spec`.
  - `<summary>`: imperative, lower case, no period, max 72 characters.
- Requirement IDs: `FR-<AREA>-NN` and `NFR-<AREA>-NN` (e.g. `FR-VAL-06`) are the project requirements in
  `requirements.md`. `003/FR-002` is requirement FR-002 inside spec folder 003; each one names the
  project requirement it implements.
- Project-wide technical decisions are ADRs in `docs/adr/NNN-title.md`; feature-level ones are `TD-001`… in `design.md`.
- Agents draft, humans approve: no agent flips `.status` or merges.
  Every PR fills in the AI usage section of `.github/pull_request_template.md`.

## Anti-Patterns

- Calling another component's database, or sharing models across components.
- Retrying a non-idempotent call.
- Publishing an event outside the transaction that made the change.
- Approving your own gate, or treating an existing `design.md` as approved.
- Fixing code to pass a review when the spec was wrong; fix the spec first.

## Open Questions

- Coverage threshold (NFR-TST-08). Proposal: CI fails if line coverage of new or changed code is below 80 %,
  the default quality gate in SonarQube; no gate on total coverage, so generated code and early scaffolding don't block merges.
- How many approvals each gate needs (proposal: 1, 2 for requirements).
- Component names (the scopes above are a proposal) and who owns each one.
