# Proposal

## Why

`add-broker-observability` (#141) added Prometheus, Grafana and a Broker dashboard. No backend exposes HTTP metrics yet, though, so nobody can see the traffic, errors or latency of core, ticketing and notification. Those are what a demo or an incident needs first, and NFR-OBS-02 currently covers only the broker. Issue #153 closes that gap with one shared middleware, a scrape job per service, a provisioned Services dashboard and an alert on a sustained server-error rate.

Requirements: NFR-OBS-02 (Must), NFR-OBS-05 (Should), NFR-SEC-05 (Should), NFR-DAT-01 (Must)

## What Changes

- **Request metrics in every backend:** a middleware in `shared/platform_common`, installed by `install_runtime`, counts the HTTP requests of core, ticketing and notification by route template, method and status code, and records how long each one takes. Each service serves the result on `GET /metrics` in the Prometheus text format. The three services get the same metrics without per-service code.
- **Internal only:** web's nginx proxy answers `404` for `/api/{core,ticketing,notification}/metrics`, so the metrics are not reachable through the public web entry point. Prometheus reads them directly on the Compose `app` network.
- **Collection:** `infra/observability/prometheus/prometheus.yml` gains the jobs `core`, `ticketing` and `notification`, every 15 s, kept for 7 days like the broker metrics. Compose and the VM use the same file, so both collect them.
- **Services dashboard:** a second dashboard, provisioned from `infra/observability/grafana/dashboards/services.json`, shows for each service its requests per second, its 4xx and 5xx rates, its p95 latency, and whether it is up.
- **Alert:** a `ServiceErrorRate` rule fires when more than 5% of a service's requests return 5xx for 5 minutes. It is delivered by the existing Alertmanager email path, and `promtool` tests it in CI like the broker rules.
- **Contracts:** `GET /metrics` is added to `contracts/openapi/{core,ticketing,notification}-v1.yaml` under the `runtime` tag, next to `/health` and `/version` (notification's contract test requires every implemented route to be documented). This is additive and not breaking.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `service-observability`: adds request metrics for the three backends, their collection, the Services dashboard and the `ServiceErrorRate` alert. The existing broker and log requirements are unchanged.

## Impact

- **Owning component:** `service-observability` is platform-wide. The middleware lives in `shared/platform_common` (used by core, ticketing and notification), and its collection, dashboard and alert live in `infra/observability/`.
- **Affected components:**
  - **core, ticketing, notification:** each API gains `GET /metrics` through `install_runtime`. Each `requirements.txt` gains a pinned `prometheus-client`. No handler, service or repository code changes. Their owners review, as issue #153 asks.
  - **web:** `web/nginx.conf` blocks the three metrics paths. No screen changes.
  - **Message broker:** not affected.
- **Contracts:** `contracts/openapi/core-v1.yaml`, `ticketing-v1.yaml` and `notification-v1.yaml` each gain `/metrics`. No event or schema changes.
- **Events and migrations:** none. Metrics live only in memory in each process and in Prometheus's volume.
- **Deployment configuration:** `infra/observability/prometheus/prometheus.yml` (three jobs), `alerts.yml` and `alerts.test.yml` (`ServiceErrorRate`), and `infra/observability/grafana/dashboards/services.json`. The dashboard provider already loads every file in that folder. No new service, port or environment variable, so the VM's `.env` needs nothing new.
- **Tests:**
  - Unit tests in `tests/` for the middleware: a request increments its counter with the route template, an unknown path is labelled without its raw URL, a 5xx is counted, and duration comes from an injected timer.
  - Notification's existing route-versus-contract test, and contract tests that `/metrics` is documented in all three files.
  - `tests/test_observability_config.py` for the scrape jobs and the Services dashboard JSON, checked like the Broker one.
  - A test that web's nginx configuration blocks the metrics paths.
  - `promtool test rules` for `ServiceErrorRate`.
- **Documentation:** a runbook section for `ServiceErrorRate`, a short "Services dashboard" note next to the broker one, and the ADR-014 table of observability paths gains `prometheus -> core, ticketing, notification`.
