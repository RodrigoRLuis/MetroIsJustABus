# Tasks

## 1. Contracts

- [x] 1.1 Add `GET /metrics` to `contracts/openapi/core-v1.yaml`, `ticketing-v1.yaml` and `notification-v1.yaml`, in each file's own style for runtime endpoints (core and notification: `tags: [runtime]`, `x-implemented: true`; ticketing's `/health` and `/version` use neither, so its `/metrics` doesn't either), with a `200` `text/plain` response and a description saying the endpoint is internal and not routed by the web proxy. Add `test_nfr_obs_02_metrics_endpoint_documented_in_every_backend_contract` to `tests/test_contracts.py`. Verify: `python -m pytest tests/test_contracts.py` passes, and the OpenAPI validator in that file accepts all three files. (Refs: NFR-OBS-02, NFR-COM-03, TD-007)

## 2. Shared request-metrics hook

- [x] 2.1 Pin `prometheus-client` (latest release, checked on PyPI at implementation time) in `core/requirements.txt`, `ticketing/requirements.txt` and `notification/requirements.txt`. Verify: `pip install -r` succeeds for each, and the three pins are the same version. (Refs: NFR-OBS-02, TD-002)
- [x] 2.2 Write `shared/platform_common/metrics.py` with `install_metrics(app, timer=time.perf_counter)`: a per-app `CollectorRegistry` in `app.extensions["metrics"]`, `http_requests_total` and `http_request_duration_seconds` (labels `route`, `method`, `status`, the buckets from TD-001), the `before_request` and `after_request` hooks that skip `/health`, `/version` and `/metrics` and label unmatched paths `unmatched`, and `GET /metrics`. A recording error is logged and the response returned unchanged. Call it from `install_runtime`. (Refs: NFR-OBS-02, TD-001, TD-002)
- [x] 2.3 Add `tests/test_request_metrics.py`, with a minimal Flask app and an injected fake timer: `test_nfr_obs_02_request_increments_counter_with_route_template`, `test_nfr_obs_02_duration_observed_from_injected_timer`, `test_nfr_obs_02_server_error_counted_with_status` (a handler returning 503, and one raising an unhandled exception giving 500), `test_nfr_obs_02_unknown_path_labelled_unmatched`, `test_nfr_obs_02_operational_endpoints_not_counted`, `test_nfr_obs_02_recording_failure_keeps_response`, and `test_nfr_obs_02_two_apps_in_one_process_have_separate_counts`. Verify: `python -m pytest tests/test_request_metrics.py` passes. (Refs: NFR-OBS-02, TD-001, TD-002)
- [x] 2.4 Add one test per backend, `test_nfr_obs_02_<component>_exposes_request_metrics` in `core/tests`, `ticketing/tests` and `notification/tests`. Each calls a real route through the component's `create_app()` test client, then checks that `/metrics` shows that route template counted once. Verify: the three tests pass, and so does the full `python -m pytest --cov=shared --cov=core --cov=ticketing --cov=notification`, including notification's `test_nfr_com_03_implemented_routes_match_contract`. (Refs: NFR-OBS-02, TD-001, TD-007)

## 3. Keep the endpoint internal

- [x] 3.1 Add the `location ~ ^/api/(core|ticketing|notification)/metrics/?$ { return 404; }` block to `web/nginx.conf`, before the proxy locations. Add `test_nfr_sec_05_web_proxy_blocks_backend_metrics` to `tests/test_deployment_config.py`, checking the block exists for all three components and returns 404. Verify: the test passes. (Refs: NFR-SEC-05, TD-004)
- [x] 3.2 In the development deploy check of `.github/workflows/ci-cd.yml`, next to the existing `:8080` probes, check that `/api/core/metrics`, `/api/ticketing/metrics` and `/api/notification/metrics` return `404` through the proxy, and that `curl http://localhost:8000/metrics` returns `200` with `http_requests_total`. Verify: run the same `curl` commands against a local `docker compose --env-file .env.example up --build -d` and record the status codes in `review.md`. (Refs: NFR-SEC-05, NFR-OBS-02, TD-004)

## 4. Collection, dashboard and alert

- [x] 4.1 Add the `core`, `ticketing` and `notification` scrape jobs to `infra/observability/prometheus/prometheus.yml`. Add `test_nfr_obs_02_prometheus_scrapes_every_backend` to `tests/test_observability_config.py`, checking that each job's target matches the Compose service and port. Verify: the test passes, `promtool check config prometheus.yml` (as CI runs it) exits 0, and in a local stack `up{job=~"core|ticketing|notification"}` is `1` for all three in Prometheus. (Refs: NFR-OBS-02, NFR-DAT-01, TD-003)
- [x] 4.2 Create `infra/observability/grafana/dashboards/services.json` (`uid: "services"`, the five panels of TD-005, data source uid `prometheus`). Add `test_nfr_obs_02_services_dashboard_shows_rate_errors_latency_and_health` to `tests/test_observability_config.py`, as TD-005 describes. Verify: the test passes. In a local stack, after some requests (including a 404 and a 503 from core with its database stopped), the dashboard shows one series per service in every panel and ticketing as down when it is stopped. Save a screenshot as `services-dashboard.png` in this change folder. (Refs: NFR-OBS-02, TD-005)
- [x] 4.3 Add the `services` group with `ServiceErrorRate` (TD-006) to `infra/observability/prometheus/alerts.yml`, and add to `alerts.test.yml` one case per spec scenario: sustained 10% 503s fires naming the job; a 2-minute burst, only 4xx, and no traffic do not fire. Verify: `promtool check rules` and `promtool test rules alerts.test.yml`, as CI runs them, exit 0. (Refs: NFR-OBS-05, TD-006)

## 5. Documentation

- [x] 5.1 Write `docs/service-operations.md`: what the Services dashboard shows, how to read each panel, the `ServiceErrorRate` runbook section (anchor `#serviceerrorrate`: find the failing route in the dashboard, then the logs in Loki by `service` and `correlation_id`), and why `/metrics` is internal. Add the `prometheus -> core, ticketing, notification` row to the ADR-014 paths table (TD-008). Verify: the alert's `runbook` annotation resolves to that heading, and the links from `docs/broker-operations.md` to it work. (Refs: NFR-OBS-02, NFR-OBS-05, NFR-MNT-03, TD-006, TD-008)

## 6. Review

- [x] 6.1 Write `review.md` in this change folder. Give each claim a PASS or DEFERRED verdict, with the command, its exit code and the rationale: the request metrics in all three backends (2.3, 2.4), the proxy returning 404 (3.1, 3.2), the scrape jobs (4.1), the provisioned dashboard and its screenshot (4.2), the alert tests (4.3), the contracts (1.1), and `openspec validate add-service-request-metrics --strict`. A deferred claim states its follow-up, for example a VM check that only the first production deploy can run. (Refs: NFR-OBS-02, NFR-OBS-05, NFR-SEC-05, NFR-MNT-01)

## Workflow follow-up

- The PR needs approval from the core, ticketing and notification owners, because `shared/platform_common` changes every backend (issue #153).
- After the first production deploy, check on the VM that the Services dashboard has data and that `/api/core/metrics` returns 404 through the proxy.
- Archive the change as the last commit of the implementation PR, when a human asks.
