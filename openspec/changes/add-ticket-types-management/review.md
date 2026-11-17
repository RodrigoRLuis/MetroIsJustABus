# Implementation review

Independent implementation is verified. The change is **not complete**: the Core
JWT agreement and its dependent production integration remain unresolved. The
user explicitly authorized continuing independent work; no JWT settings, claim
names, signing keys or cryptographic acceptance results were invented.

FR-TKT-02 public consultation is implemented. FR-TKT-01's domain, persistence,
maintenance service and injectable handlers are implemented, but production admin
routes are deliberately not registered before the real JWT verifier exists.
Unit tests inject explicitly test-only verified principals; these do not prove
cryptographic verification or deployed staff authorization. Missing-trust startup
checks remain deferred, rather than changing legacy health/version startup into
a guessed authentication policy. FR-TKT-09's immutable revision preparation is
verified; actual issued-ticket preservation belongs to future acquisition work.

| Claim | Command / evidence | Exit code | Verdict | Requirements / tasks |
|---|---|---:|---|---|
| Contract document, security declarations, examples and negative conformance checks pass before endpoint implementation | `.venv/Scripts/python -m pytest ticketing/tests/contract -q` — 11 passed | 0 | PASS | FR-TKT-01/02, NFR-COM-03, NFR-TST-04; 2.1, technical portion of 2.2 |
| JWT agreement exists | Read Core, contracts, docs/adr and auth references; no profile found | N/A | DEFERRED | Core owner must supply TD-005's profile/ADR; tasks 1.1, 4.2 and dependent verification remain open |

## Session observations

- Docker required sandbox escalation; approved access works. Cached images and
  `.venv` dependencies were inspected/reused; no global packages changed.
- Attempting to initialize `.venv` encountered an ensurepip permission error;
  its existing interpreter works. Subsequent dependency verification/install
  completed with exit 0 and all pinned packages already present.
- The initial host contract run reported dependency deprecation and pytest cache
  permission warnings. No failed assertion was suppressed.
- No delegation, commits, pushes, merges, archive or shared pipeline changes.

## Final verification evidence

Commands ran from the repository root in this session with the existing `.venv`
interpreter (Python 3.13), pinned Ticketing dependencies, Docker Desktop, a newly
built Python 3.12 Ticketing image and real PostgreSQL 17. The container suite
validated deployed HTTP behaviour; repository tests used isolated real databases.
No authentication-dependent test was represented as passed or silently skipped.

| Claim | Command / evidence | Exit code | Verdict | Requirements / tasks |
|---|---|---:|---|---|
| Independent implementation passes all four test levels, including combined historical-terms maintenance/restart and image rollback | `.venv/Scripts/python -m ticketing.tests.run --independent` (final run: `reports/ticketing/final-independent.log`; JUnit in `reports/ticketing/ticket-types-test-f6ffb5a4c244/results.xml`) | 0 | PASS | FR-TKT-01 domain/data/adapter portion, FR-TKT-02, FR-TKT-09 preparation; 1.3, 3.1-3.4, 4.1, 5.4, 6.2 |
| Final independent suite has no skipped or failed tests | Parsed final JUnit with `.venv/Scripts/python -c` and asserted no skipped/failure/error nodes: 144 cases (96 unit, 11 contract, 29 integration, 7 acceptance, 1 existing health check) | 0 | PASS | NFR-TST-01/02/03/04/06/07/09; scope is explicitly independent |
| Full feature verification reports the unresolved blocker | `.venv/Scripts/python -m ticketing.tests.run --all` (`reports/ticketing/full-run.log`): child pytest exit 0, 144 passed, zero skips; outer runner exit 2 for missing JWT integration | 2 | DEFERRED | Core/Ticketing owners must resolve 1.1/4.2 and add signed-token/deployed admin acceptance before 6.3 can pass |
| Existing repository checks remain green with external suites visibly distinguished | `.venv/Scripts/python -m pytest -q -p no:cacheprovider`: 116 passed, 36 explicitly external tests skipped because URLs are absent | 0 | PASS | Baseline regression only; not used as real-dependency evidence. All 36 external cases ran without skips in the container suite |
| Static analysis | `.venv/Scripts/python -m ruff check shared core ticketing notification tests` | 0 | PASS | Applicable static checks for this change |
| Shared Compose configuration remains valid | `docker compose --env-file .env.example config --quiet` | 0 | PASS | Existing topology preserved |
| OpenSpec change is valid | `node C:/Users/simao/AppData/Local/npm-cache/_npx/38a755d445bad671/node_modules/@fission-ai/openspec/bin/openspec.js validate add-ticket-types-management --strict` | 0 | PASS | NFR-MNT-01, planning consistency |
| Patch has no whitespace errors | `git diff --check` | 0 | PASS | Repository hygiene |
| Existing migrations, other services, shared runtime/config and shared workflows are unchanged | `git diff --exit-code -- .github/workflows core notification web shared .env.example docker-compose.yml pyproject.toml ticketing/migrations/001_foundation.sql` | 0 | PASS | Architecture/scope and immutable released migrations |

The final independent run retained its source archive, logs, JUnit and
`images.json` in `reports/ticketing/ticket-types-test-f6ffb5a4c244/` (git-ignored).
The preceding full-command run retained equivalent evidence in
`reports/ticketing/ticket-types-test-d376cdd9cf0b/`. Both apply migration versions
1 and 2, preserve foundation rows, roll back to an image built from committed
`49c3d7f1502a212baa8d265479a171b8d95221ac`, and restore the new working-tree image.
The images file records immutable image IDs; the new image is explicitly an
uncommitted worktree, so no new commit-to-image/deployment claim is made.

## Traceability and acceptance limits

| Spec behaviour / requirement | Actual verification | Verdict and remaining work |
|---|---|---|
| Staff creation and maintenance; FR-TKT-01 | Unit `test_fr_tkt_01_http_create_replace_admin_reads`, validation/guard tests; real repository create/replace/deactivate/reactivate tests | PASS for independent layers; DEFERRED for production staff JWT/HTTP (Core/Ticketing, 4.2/5.1-5.3) |
| Concurrent replacements and duplicate names | `test_fr_tkt_01_concurrent_replacement_one_winner`, `test_fr_tkt_01_concurrent_duplicate_name`, inactive-name collision and rollback tests | PASS |
| Public consultation; FR-TKT-02 | `test_fr_tkt_02_passenger_consults_available_terms_acceptance`, inactive/unknown detail, pagination, error contracts and forbidden public filters | PASS; public read access needs no account/token |
| Supporting-service failure isolation | Deployed topology contains only Ticketing and PostgreSQL; `test_fr_tkt_02_catalogue_has_no_supporting_service_dependency` proves consultation without Core/broker/notification | PASS for public consultation; DEFERRED for real signed staff operations (Ticketing after 4.2) |
| Local JWT and staff authorization; FR-ACC-02/04, NFR-SEC-01 | Handler tests prove verified-principal guard order and 401/403 mapping before payload/persistence; production test verifier is absent | DEFERRED: no agreed verifier, signed-token failure matrix, rotation/revocation behaviour or mandatory auth-config startup tests. Core owner supplies profile; Ticketing implements/tests it |
| Validated definitions and stable errors | Unit boundary/structure/content/body-size tests, actual OpenAPI response assertions, real PostgreSQL constraints, correlated HTTP errors | PASS independently; deployed signed-admin error cases remain DEFERRED with 5.2 |
| Immutable terms; FR-TKT-09 | SQL rejects UPDATE/DELETE; current-selection/name FK; `test_fr_tkt_09_pinned_terms_survive_maintenance_acceptance` changes every field, deactivates, restarts DB/API and checks original row and public 404 | PASS for revisions; DEFERRED for actual issued tickets (future acquisition owner must pin revision/snapshot and add issued-ticket acceptance) |
| UTC elapsed validity; NFR-DAT-03 | Spring/autumn Lisbon transition, midnight/late-service-time and naive-clock unit tests | PASS for catalogue; JWT time-boundary tests DEFERRED with Core profile / task 4.3 |
| Safe creation retries; NFR-COM-06 | Same-key concurrent create, payload conflict, principal isolation, replay after edit/lost response, and lost commit acknowledgement injection against real PostgreSQL | PASS for repository/service; replay auth uses only verified-principal handler fixtures until real JWT integration |
| Atomic durable persistence and failure handling | Real lock timeout, connection deadline/capacity/late-close tests, rollback fault injection, stopped DB returning correlated HTTP 503, DB/API restarts, consistent count/items snapshot during concurrent insert | PASS for independent feature; deployed signed-admin failure cases remain DEFERRED with 6.1 |
| Compatible migrations; NFR-DEP-08 | Fresh/upgrade/rerun/concurrent runner, failed file rollback/retry, checksum drift, startup gate and actual previous-image rollback tests | PASS; versions 1/2, no volume reset used as an upgrade repair |
| Contract-first independently verified delivery | Contract and negative fixtures ran before handlers; actual response validation detects deliberately incompatible payloads | PASS technically; concrete interface-owner review DEFERRED (Ticketing/Web/Core, 2.2). No agent grants owner approval |

## Completed and remaining tasks

Completed with fresh scoped evidence: **1.3, 2.1, 3.1, 3.2, 3.3, 3.4, 4.1, 5.4,
6.2, 6.4**. The runner/infrastructure task does not imply the full feature is
green. Remaining tasks stay unchecked:

| Task | Reason / owner / follow-up |
|---|---|
| 1.1, 4.2 | Core owner: agree algorithms, issuer, audience, trusted key provisioning/rotation, stable identity/role claim schema, temporal claims/skew/lifetime, revocation expectations and actual config names. Ticketing then adds the verifier, required-config startup checks and signed fixtures. No new runtime Core call is permitted |
| 1.2 | Product assumptions were approved by the user's implementation request, but issue-owner/repository access must still verify the sub-issue number/body and parent #24 linkage; no number is invented |
| 2.2 | Technical conformance fixtures are complete; Ticketing/Web owner review and Core JWT semantics review remain external. The local draft code is reviewable; it has not been approved or deployed on owners' behalf |
| 4.3 | Catalogue UTC/DST tests pass; Core/Ticketing must finish JWT temporal boundary checks after agreement |
| 5.1, 5.2, 5.3 | Public endpoints and adapter tests exist; production admin registration, actual JWT authorization and signed-token deployed acceptance remain blocked. Do not register the test-only principal fixture in production |
| 6.1 | Independent failure/recovery cases pass; Ticketing must repeat relevant mutation/security failures through real authorized deployed admin operations after 4.2 |
| 6.3 | Full command intentionally exits 2; no approved auth ADR, full acceptance or new commit/deployment traceability exists. Re-run complete checks once integration is agreed; commits/deployment require separate user authorization |

## Changes outside Ticketing and CI follow-up

Applied outside Ticketing only as required by the approved scope: additive
`contracts/openapi/ticketing-v1.yaml`, `README.md`, `docs/ticket-types.md`, and this
change's task/evidence artifacts. Core, Notification, Web, shared runtime, shared
Compose, `.env.example`, `pyproject.toml` and all shared CI workflows are unchanged.

The pipeline owner needs approval to replace/add its Core-only dependency install
with installation of `ticketing/tests/requirements.txt`, and execute
`python -m ticketing.tests.run --all` in a Docker-capable job after the JWT blocker
is resolved. Contract tests intentionally fail collection if required validation
dependencies are missing; they are not hidden behind import-skips. Authentication
configuration in `.env.example` and Ticketing's shared Compose environment, and
an owner-approved project ADR, are future coordinated edits after the Core
agreement; no concrete names/values are assumed here.

## Defects, rework and AI activity

- Initial static checks found formatting/unused-import issues; fixed before final
  clean Ruff run. A formatting-only edit to the existing health test was restored.
- Windows sandbox temp-directory permissions caused migration-fixture setup
  errors. Approved external test execution ran the unchanged assertions successfully.
- An oversized parameter value produced an excessive pytest test identifier;
  replaced only the identifier with descriptive IDs, retaining the full payload.
- First deployed run: 3 failures / 28 dependency setup errors after Docker changed
  ephemeral published ports on restart. Fixed test topology with stable per-run
  bindings. Next run: 137 passed / 1 failure revealed DNS resolution exceeding
  libpq's timeout. Added a bounded, capacity-limited connection attempt with late
  connection cleanup; unchanged outage assertion then passed. Later final run:
  144 passed, zero skips/failures/errors. Failed-run logs/JUnit remain under reports.
- Deprecated JSON Schema reference APIs were replaced with the installed
  `referencing` registry; no warning filter or assertion suppression was added.
- One primary coding agent, no subagents. Human input: approved change and explicit
  independent-work instruction; Docker/test escalations authorized. Core JWT
  clarification was requested and no agreement arrived during this session.
- No purchase, payment, ticket validation, occupancy, new service communication,
  commit, push, merge, archive, or shared pipeline edit was performed.

## File inventory

Modified tracked files:

- `README.md`
- `contracts/openapi/ticketing-v1.yaml`
- `ticketing/Dockerfile`
- `ticketing/app.py`

Created implementation/test files:

- `docs/ticket-types.md`
- `ticketing/domain/__init__.py`
- `ticketing/domain/ticket_types.py`
- `ticketing/handlers/__init__.py`
- `ticketing/handlers/ticket_types.py`
- `ticketing/migrate.py`
- `ticketing/migrations/002_ticket_types.sql`
- `ticketing/repositories/__init__.py`
- `ticketing/repositories/connection.py`
- `ticketing/repositories/ticket_types.py`
- `ticketing/services/__init__.py`
- `ticketing/services/ticket_types.py`
- `ticketing/start.py`
- `ticketing/tests/__init__.py`
- `ticketing/tests/acceptance/__init__.py`
- `ticketing/tests/acceptance/conftest.py`
- `ticketing/tests/acceptance/test_catalogue.py`
- `ticketing/tests/acceptance/test_rollback.py`
- `ticketing/tests/conftest.py`
- `ticketing/tests/contract/__init__.py`
- `ticketing/tests/contract/test_ticket_types.py`
- `ticketing/tests/docker-compose.yml`
- `ticketing/tests/integration/__init__.py`
- `ticketing/tests/integration/test_failures.py`
- `ticketing/tests/integration/test_migrate.py`
- `ticketing/tests/integration/test_repository.py`
- `ticketing/tests/integration/test_snapshot.py`
- `ticketing/tests/requirements.txt`
- `ticketing/tests/run.py`
- `ticketing/tests/unit/__init__.py`
- `ticketing/tests/unit/test_connection.py`
- `ticketing/tests/unit/test_handlers.py`
- `ticketing/tests/unit/test_runner.py`
- `ticketing/tests/unit/test_start.py`
- `ticketing/tests/unit/test_ticket_types.py`

Change artifacts updated: tasks.md checkboxes/progress and this review.md. Existing proposal, design, spec and .openspec.yaml were preserved.

Final rollback image IDs:

- Previous: sha256:3037d84dfe309c33dd389dc91486f96bc4fe996cab0c5e9c14595eb407d46b0e
- Current: sha256:df66d782a1740cb5b3b7cd4ed9c7e607533e718b76efea13522caf5b86c53068

After final error-example/currency-schema clarification, `.venv/Scripts/python -m pytest ticketing/tests/unit ticketing/tests/contract -q -p no:cacheprovider` passed 107 tests (exit 0); Ruff, strict OpenSpec validation and git diff --check also passed again. This contract/documentation refinement did not change deployed service code.

## CI collection fix implemented (2026-11-17)

The user explicitly authorized the minimum shared CI changes after reviewing the
dependency investigation. This section supersedes the earlier CI-owner follow-up
and statements that shared CI was unchanged for the initial feature work. The
authentication-related feature tasks remain incomplete; their status is not changed
by fixing collection and running all currently implemented tests.

### Root cause and applied changes

The backend job installed only Core requirements while collecting all service
tests. PyYAML, jsonschema, openapi-spec-validator and the transitive referencing
dependency were absent. Four Ticketing modules failed collection through the
contract-helper import chain. The existing Ticketing test manifest already
declared the required validators; neither `pyproject.toml` nor the dependency
manifests required edits.

| Modified file | Reason |
|---|---|
| `.github/workflows/ci-cd.yml` | Install Core, Notification and Ticketing test manifests together and run pip check. Preserve existing repository coverage and add skip reasons. Fetch the PR base history, execute the isolated real-dependency suite with the PR base SHA, and upload its logs/JUnit on failure or success. Other three jobs remain identical. |
| `ticketing/tests/run.py` | Accept `--previous-ref`, default locally to `HEAD^`, and use the selected ref for both archive and recorded commit. CI explicitly supplies the PR base SHA, rather than incorrectly treating HEAD as a previous release. |
| `ticketing/tests/unit/test_runner.py` | Four regression cases verify symbolic/explicit previous-reference selection, source archive/metadata consistency and CLI forwarding. Existing tests and dependency failures remain enforced. |
| `docs/ticket-types.md` | Document the applied CI dependency/live-suite execution and explicit rollback baseline selection; remove the outdated Core-only CI description. |
| This `review.md` | Record actual fix scope, commands, results and remaining limits. |

No application handler/service/repository, API contract, migration, Core,
Notification, Web, runtime configuration, existing dependency pin or pytest
collection rule was changed. No existing test was removed, disabled or weakened.

The ordinary coverage run reports external fixtures absent with explicit `-ra`
reasons. The following live suite runs the same implemented Ticketing collection
with `--ticketing-external`, making missing real dependencies fail. Its final
JUnit contains all 36 external cases and no skips. `--independent` does not
deselect tests: it reports success for implemented checks while preserving the
separate `--all` incomplete-feature status for unresolved Core JWT integration.

### Fresh verification of the applied files

| Claim | Actual command / evidence | Exit | Verdict |
|---|---|---:|---|
| CI dependency installation resolves all component/test requirements | Isolated Python 3.11 environment: `python -m pip install -r core/requirements.txt -r notification/requirements.txt -r ticketing/tests/requirements.txt pytest-cov typeguard`; log `reports/ci-fix-applied/dependencies.log` | 0 | PASS |
| Installed dependencies are consistent | `reports/ci-ticketing/venv/Scripts/python -m pip check` | 0 | PASS |
| Existing coverage execution retains Core/Notification and collects Ticketing successfully | Clean Linux `python:3.11-slim` container: same combined install, pip check, then `python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification -ra -o cache_dir=/tmp/pytest-cache`; 120 passed, 36 explicitly external skips. Log `reports/ci-fix-applied/linux-coverage.log` | 0 | PASS |
| All implemented Ticketing levels execute against real dependencies | `.venv/Scripts/python -m ticketing.tests.run --independent --previous-ref 49c3d7f1502a212baa8d265479a171b8d95221ac`; 148 passed, zero skips/failures/errors. Log `reports/ci-fix-applied/live-tests.log` | 0 | PASS |
| Live suite includes the new rollback-reference regressions and every external case | Parsed `reports/ticketing/ticket-types-test-754360b56e89/results.xml`: 100 unit, 11 contract, 29 integration, 7 acceptance and 1 existing health check; asserted all failure/error/skip counts zero | 0 | PASS |
| Static checks | `.venv/Scripts/python -m ruff check shared core ticketing notification tests` | 0 | PASS |
| OpenSpec governance | Cached CLI `openspec validate --all --strict`: active change and both main specs pass | 0 | PASS |
| Shared workflow change is narrowly scoped | Parsed old/new workflow; asserted same four jobs, other three jobs identical, combined manifests present and existing four-component coverage arguments retained | 0 | PASS |
| Patch whitespace and unrelated code preservation | `git diff --check` and `git diff --exit-code` scoped to application/other-service/configuration/dependency-manifest paths | 0 | PASS |
| Hosted GitHub Actions run and authentication-dependent full acceptance | Not triggered; user will review and push. Core JWT profile remains unresolved; no claim of completed staff JWT verification | N/A | DEFERRED |

The live run built the previous image from the actual pre-feature commit
`49c3d7f1502a212baa8d265479a171b8d95221ac`, applied migration versions 1/2, checked
rollback and restored the new image. Exact image IDs are retained in
`reports/ticketing/ticket-types-test-754360b56e89/images.json`. Containers and
volumes created by the runner were cleaned up; existing user services were untouched.

Local verification limitations: the coverage target was Linux Python 3.11.18;
real-dependency orchestration ran on Windows/Python 3.13 with Linux Python 3.12
Ticketing and PostgreSQL 17 containers. This reproduces the checks, not the full
hosted Actions runner/action service. An initial local coverage invocation failed
before collection because its redirected log shared the coverage-data filename
prefix and was locked during coverage cleanup. Separate output locations and the
clean Linux rerun resolved that tooling collision without changing any test.

One primary agent, no delegated tasks. Human authorization was the user's explicit
request to implement the CI fixes; approved tool execution was used for isolated
dependency installs and Docker tests. No commit, push, merge or archive was performed.
