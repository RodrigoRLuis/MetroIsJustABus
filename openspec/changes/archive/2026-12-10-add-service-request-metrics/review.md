# Review: add-service-request-metrics

Evidence from commands run during implementation on 2026-12-10. Each claim: Command, Exit code, Verdict.

## 1.1 `/metrics` documented in every backend contract

- **Claim:** core, ticketing and notification OpenAPI files document `GET /metrics` (text/plain, no token, internal); all contract documents stay valid.
- **Command:** `python -m pytest tests/test_contracts.py -q`
- **Exit code:** 0 (278 passed)
- **Verdict:** PASS

## 2.1 `prometheus-client` pinned in the three backends

- **Claim:** core, ticketing and notification pin the same `prometheus-client==0.26.0` (latest on PyPI on 2026-12-10), and their requirements install together.
- **Command:** `python -m pip install -r core/requirements.txt -r ticketing/requirements.txt -r notification/requirements.txt`; `grep -h prometheus */requirements.txt`
- **Exit code:** 0
- **Verdict:** PASS

## 2.2–2.3 Shared request-metrics hook

- **Claim:** `shared/platform_common/metrics.py`, installed by `install_runtime`, counts requests by route template, method and status, observes their duration from an injected timer, labels unmatched paths `unmatched`, skips `/health`, `/version` and `/metrics`, keeps one registry per app, and never changes or fails a response.
- **Command:** `python -m pytest tests/test_request_metrics.py -q`; `ruff check shared tests core ticketing notification`
- **Exit code:** 0 (9 passed); 0
- **Verdict:** PASS
- **Notes:** the first run failed two tests, which showed that the `before_request` hook timed `/metrics` too and that a timer error there would have failed the request. Both hooks now skip uncounted paths and swallow their own errors, and `test_nfr_obs_02_timer_failure_at_start_keeps_response` covers the second case. `install_metrics` also takes the component name, for its log lines. Neither changes the spec or the design's decisions.

## 2.4 Every backend exposes request metrics

- **Claim:** core, ticketing and notification, built by their own `create_app()`, count a real route on `/metrics` (`test_nfr_obs_02_core_exposes_request_metrics`, `..._ticketing_...`, `..._notification_...`). Notification's `test_nfr_com_03_implemented_routes_match_contract` still passes with the new route.
- **Command:** `python -m pytest -q -p no:cacheprovider`
- **Exit code:** 1 (1213 passed, 665 skipped, 1 failed)
- **Verdict:** PASS
- **Notes:** the one failure, `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`, runs the CI key-generation script through `bash` and `openssl`, which fail on this Windows machine. It fails the same way on the unchanged code (`git stash -u`, then that test alone, exit 1), so it is not caused by this change; CI runs it on Linux. The 665 skipped tests are the integration tests that need `TEST_POSTGRES_URL` and `TEST_RABBITMQ_URL`. CI runs them.

## 4.3 `ServiceErrorRate` alert

- **Claim:** `ServiceErrorRate` fires for sustained 10% 503s from core and names the job. It does not fire for a 2-minute burst (ticketing), for 4xx only (notification), or with no traffic.
- **Command:** `promtool check config prometheus.yml` and `promtool test rules alerts.test.yml`, run with `prom/prometheus:v3.16.0`, the image CI uses
- **Exit code:** 0 (`SUCCESS: 6 rules found`; `SUCCESS`)
- **Verdict:** PASS
- **Notes:** while writing these tests, the design's `[5m]` window turned out to fire for the 2-minute burst, which contradicts the spec. With human approval, TD-006 now uses `[2m]`, and the spec's requirement sentence names the 2-minute window; its scenarios are unchanged. To check that the burst case actually tells the windows apart, the same tests ran against a copy of `alerts.yml` with `[5m]`: promtool exits 1, with an unexpected `job="ticketing"` alert at 9m30s. An earlier version of the case, with 1-minute samples, passed under both windows and was replaced.

## 5.1 Documentation

- **Claim:** `docs/service-operations.md` covers the metrics, why `/metrics` is internal, each panel of the Services dashboard, and the `ServiceErrorRate` runbook. The alert's `runbook` annotation resolves to its `#serviceerrorrate` heading. `docs/broker-operations.md` links to it, and the ADR-014 table of paths has the `prometheus -> core, ticketing, notification` row (TD-008).
- **Command:** a Python check that resolves the `runbook` annotation of `alerts.yml` to a heading, and every relative `.md` link of both runbooks to a file
- **Exit code:** 0 (anchor found; all 6 links exist)
- **Verdict:** PASS

## 3.1–3.2 Metrics not reachable through the web proxy

- **Claim:** `web/nginx.conf` answers 404 for `/api/{core,ticketing,notification}/metrics` without forwarding them, other routes are still proxied, and a backend serves `/metrics` directly on its own port. The CI development deploy check now asserts the same.
- **Command:** `python -m pytest tests/test_deployment_config.py -k metrics` (static check of the rule). A local stack (`docker compose -p metrics-check` with the repository's compose file, a scratch override that moved the host ports to 18000–18002, 18080 and 13000 because another local stack held the usual ones, and a throwaway key pair from `infra/dev_keys.py`), checked with the CI step's own commands against those ports.
- **Exit code:** 0. `curl :18000/metrics` shows `# TYPE http_requests_total counter`. The proxy returned 404 for each of the three `/metrics` paths and for the variants `/api/core//metrics`, `/api/core/%6Detrics` and `/api/core/metrics/`, and 200 for `/api/core/health`.
- **Verdict:** PASS
- **Notes:** none of the variants reached core: its `unmatched` count was exactly the 5 requests sent on purpose to an unknown path. The local stack's own `rabbitmq` did not start (`.erlang.cookie: eacces` on this Docker Desktop volume), so only the services this check needs were started. The APIs do not depend on the broker. The CI step itself runs on the next push.

## 4.1 Prometheus scrapes every backend

- **Claim:** Prometheus has the jobs `core`, `ticketing` and `notification`, scrapes them every 15 s, and collects their request counts.
- **Command:** `python -m pytest tests/test_observability_config.py` (`test_nfr_obs_02_prometheus_scrapes_every_backend`); `promtool check config prometheus.yml`. On the local stack, `up{job=~"core|ticketing|notification"}` and `sum by (job) (http_requests_total)` through Prometheus's query API.
- **Exit code:** 0. `up` was 1 for core, ticketing and notification, with counts collected for all three.
- **Verdict:** PASS
- **Notes:** collection on the VM uses the same file, so it is checked after the first production deploy (see 6.1).

## 4.2 Services dashboard, provisioned

- **Claim:** the Services dashboard (`uid: services`) is provisioned from `infra/observability/grafana/dashboards/services.json` without manual setup. It shows per service: up, requests per second, p95 latency, and the 4xx and 5xx rates. A stopped service shows as DOWN while the others keep their data.
- **Command:** `python -m pytest tests/test_observability_config.py` (`test_nfr_obs_02_services_dashboard_shows_rate_errors_latency_and_health`). On the local stack: Grafana's `/api/dashboards/uid/services` returned `provisioned: true` in folder MetroIsJustABus with the five panels. Each panel's query ran through Grafana's `/api/ds/query`. Traffic came through the web proxy, with `core-db` stopped (core answered 503) and then `ticketing` stopped.
- **Exit code:** 0. `up` was core 1, ticketing 0, notification 1. The 5xx panel showed core only, and the other panels showed one series per running service.
- **Verdict:** PASS
- **Evidence:** `services-dashboard.png` in this folder, taken with headless Chrome. For that screenshot only, the throwaway local Grafana ran with anonymous viewer access, from a scratch override that was never committed. The committed configuration still requires a login (`test_nfr_sec_02_grafana_requires_login_and_injected_password`).

## 6.1 Change validation and final checks

- **Claim:** the change passes strict validation; lint and the test suites touched by the change pass after all edits.
- **Command:** `openspec validate add-service-request-metrics --strict`; `ruff check shared tests core ticketing notification`; `python -m pytest tests/test_observability_config.py tests/test_request_metrics.py tests/test_contracts.py tests/test_deployment_config.py core/tests/test_core_health.py ticketing/tests/test_ticketing_health.py notification/tests -k "not key_step"`
- **Exit code:** 0; 0; 0 (671 passed, 135 skipped)
- **Verdict:** PASS

## Summary

| Claim | Requirement | Verdict |
|---|---|---|
| `/metrics` in the three contracts (1.1) | NFR-COM-03, NFR-OBS-02 | PASS |
| Request metrics from a shared hook, in all three backends (2.1–2.4) | NFR-OBS-02 | PASS |
| `/metrics` not reachable through the web proxy (3.1–3.2) | NFR-SEC-05 | PASS |
| Prometheus scrapes the three backends (4.1) | NFR-OBS-02, NFR-DAT-01 | PASS |
| Services dashboard provisioned and working (4.2) | NFR-OBS-02 | PASS |
| `ServiceErrorRate` fires for the specified conditions only (4.3) | NFR-OBS-05 | PASS |
| Runbook and ADR-014 updated (5.1) | NFR-MNT-03 | PASS |
| Collection and dashboard on the production VM | NFR-OBS-02 | DEFERRED |
| CI development deploy check of the proxy 404s | NFR-SEC-05 | PASS |
| Failure scenarios: restart, backend down, collector down (review fixes) | NFR-OBS-02 | PASS |
| Backend down: collection resumes without manual action | NFR-OBS-02 | DEFERRED |

### Deferred

- **Production VM.** The VM uses the same compose file and Prometheus configuration that were checked locally, but only a deploy can run there. Follow-up: after the first production deploy of this change, open Grafana → Services and check that the three services are UP with traffic. On the VM, check that `curl -s -o /dev/null -w '%{http_code}' http://localhost:8080/api/core/metrics` prints `404`, and record both here or in the PR.
- **Backend down, recovery.** `alerts.test.yml` shows the dashboard reading a stopped backend as down, and the local stack showed `up=0` for a stopped ticketing (4.2). That the target comes back without manual action is Prometheus's own retry on every scrape interval, and it was not observed here, because the local stack was removed before ticketing was restarted. Follow-up: during the first production check, run `dc restart ticketing` and confirm that the Services dashboard shows it UP again within 30 s.

### Deviations from the plan

- TD-006: the rate window is `[2m]`, not `[5m]`, approved by the change author during implementation. The spec's requirement sentence names that window. See 4.3.
- `install_metrics` takes the component name, for its log lines, and its `before_request` hook also catches its own errors (2.2–2.3).
- Pre-existing and not caused by this change: `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it` fails on this Windows machine (`bash` and `openssl`), and fails the same way without the change (2.4).

## Review fixes (PR review, 2026-12-10)

### CI development deploy check

- **Claim:** the development deploy job ran the new checks: the backend serves `/metrics` and the proxy answers 404 for the three paths.
- **Command:** CI/CD Pipeline run 48551773336 on `c2dbfd0`, job "Container Build & Development Deployment": https://github.com/RodrigoRLuis/MetroIsJustABus/actions/runs/48551773336/job/149181645944
- **Exit code:** success
- **Verdict:** PASS (previously DEFERRED)

### Failure scenarios with named tests

- **Claim:** every failure scenario of the delta spec now has a named test:
  - "Service restarts": the `alerts.test.yml` case "Service restarts". Core's counters reset at 5m30s: no negative rate and no `ServiceErrorRate`.
  - "Backend down": the `alerts.test.yml` case "Backend down". The dashboard's `up` query reads ticketing as 0 and the others as 1. Recovery stays DEFERRED (see Deferred).
  - "Metrics collector down": `test_nfr_obs_02_requests_served_when_metrics_never_scraped`.
- **Command:** `promtool test rules alerts.test.yml` (`prom/prometheus:v3.16.0`); `python -m pytest tests/test_request_metrics.py`
- **Exit code:** 0 (`SUCCESS`); 0 (12 passed)
- **Verdict:** PASS
- **Notes:** to check that the restart case can fail, the same case ran with `delta()` (which ignores counter resets) in place of `rate()`. promtool exits 1 at 6m with a negative value.

### Client-controlled method label

- **Claim:** a method outside GET, POST, PUT, PATCH, DELETE, HEAD and OPTIONS is labelled `other`, so unknown method tokens add no series (`test_nfr_obs_02_unknown_method_labelled_other`).
- **Command:** `python -m pytest tests/test_request_metrics.py`
- **Exit code:** 0
- **Verdict:** PASS

### Correlation ID in metrics errors

- **Claim:** `install_runtime` installs the metrics hook after the correlation hook, so a metrics error is logged with the request's correlation ID (Invariant 13, `test_nfr_obs_03_metrics_hook_runs_after_correlation_hook`).
- **Command:** `python -m pytest tests/test_request_metrics.py`
- **Exit code:** 0
- **Verdict:** PASS

### Artifact corrections

- Task 1.1 now says that ticketing's contract has no `tags` or `x-implemented` on runtime endpoints, which is how it was implemented.
- The proposal's `Requirements:` line adds NFR-DAT-01 (Must), which "Service metrics collection" implements.
