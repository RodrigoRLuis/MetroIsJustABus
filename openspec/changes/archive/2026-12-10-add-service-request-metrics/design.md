# Design

## Context

What the repository looks like on 2026-12-10, after #141 and #155:

- core, ticketing and notification are Flask apps. Each one's `create_app()` calls `platform_common.runtime.install_runtime(app, component, version, commit)`, which adds the correlation-id hooks, `GET /health`, `GET /version` and the `ConfigurationError` handler. Each runs as one process with Flask's threaded server (`python -m <component>.app`). Ticketing also starts two worker threads in that process.
- Tests call `create_app()` many times in one Python process.
- Notification's `test_nfr_com_03_implemented_routes_match_contract` requires every Flask route to be in its OpenAPI file with `x-implemented: true`, so a new route breaks it until the contract lists it. Core's and ticketing's contracts already list `/health` and `/version` the same way, though nothing checks their route sets.
- `web/nginx.conf` forwards `/api/<component>/(.*)` to `http://<component>:<port>/$1`. Without a change, `/api/core/metrics` would reach core's `/metrics`.
- Compose publishes `8000`, `8001` and `8002` on the host. The production deploy job probes `/health` and `/version` through those ports.
- Prometheus (`infra/observability/prometheus/prometheus.yml`) scrapes only `rabbitmq` and `loki`. Grafana loads every JSON file in `infra/observability/grafana/dashboards/` (provider `metroisjustabus`, `allowUiUpdates: false`). `tests/test_observability_config.py` checks the Broker dashboard's queries and data sources. CI runs `promtool check config` and `promtool test rules alerts.test.yml`.
- Compose and the VM run the same `docker-compose.yml` with the same mounted configuration (ADR-006, ADR-014).

## Goals / Non-Goals

**Goals:**

- The same metrics, with the same names and labels, from all three backends, without per-service code.
- Low, bounded label cardinality: no raw paths, ids or query strings in labels.
- Metrics never change a response and never make a request fail.
- Everything is provisioned from the repository and tested offline: no hand-made dashboard, and no alert that only a running stack can check.

**Non-Goals:**

- Metrics from `core-worker`, `notification-worker` or ticketing's in-process workers (outbox lag, event handling). They have no HTTP server, and they belong to their own changes.
- Business metrics (tickets sold, validations per minute). They count as advanced analytics, which the project context defers.
- Tracing, or using `correlation_id` as a metric label.
- A `ServiceDown` alert. The dashboard shows `up`, and the deploy probes already check `/health`. Issue #153 asks only for the 5xx alert.
- Closing the published host ports `8000`–`8002`. The team decided against it (Open Questions).

## Decisions

### TD-001: One request-metrics hook in `platform_common`, installed by `install_runtime`

**Requirements:** NFR-OBS-02.

A new module, `shared/platform_common/metrics.py`, with `install_metrics(app, timer=time.perf_counter)`. `install_runtime` calls it, so core, ticketing and notification get it with no change of their own:

```
before_request:  g.request_started = timer()
after_request:   if request.path not in {"/health", "/version", "/metrics"}:
                     route  = request.url_rule.rule if request.url_rule else "unmatched"
                     labels = route, request.method, str(response.status_code)
                     http_requests_total.labels(*labels).inc()
                     http_request_duration_seconds.labels(*labels).observe(timer() - g.request_started)
                 return response   # unchanged
GET /metrics:    generate_latest(registry), content type CONTENT_TYPE_LATEST
```

- **Metric names:** `http_requests_total` (counter) and `http_request_duration_seconds` (histogram), with labels `route`, `method` and `status`. The component is not a label: Prometheus adds `job`, which is the component name (TD-003).
- **Buckets:** 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2.5 and 5 s. They include the project's per-attempt timeouts (200 ms consultation, 250 ms validation) and the NFR-PRF-01 and NFR-PRF-02 targets (500 ms, 1 s), so p95 is accurate where it matters.
- **`after_request`:** Flask runs `after_request` for responses from error handlers and for unhandled exceptions turned into a 500 (`finalize_request(..., from_error_handler=True)`). So 4xx and 5xx are counted, which a test checks for each case. An error raised while recording is caught and logged, and the response is returned unchanged (Invariant 7).
- **Injected timer:** tests pass a fake timer, so durations are deterministic, with no sleeping or real clock (project test rule).

Alternatives considered:
- **`prometheus-flask-exporter`:** it does the same, but it adds a dependency with its own defaults, which we would have to override for labels, buckets and exclusions. It also registers metrics in the global registry (see TD-002). The code it would save is about 30 lines.
- **WSGI middleware around the app:** it doesn't know the matched route template, so it would have to label by raw path (unbounded cardinality) or match routes again.
- **Separate code in each component:** it breaks DRY and lets the three components drift apart, which issue #153 explicitly rules out.

### TD-002: One registry per Flask app, not the global one

**Requirements:** NFR-OBS-02, NFR-MNT-02.

`install_metrics` creates a `CollectorRegistry`, registers the two metrics in it, and keeps it in `app.extensions["metrics"]`. `/metrics` serves only that registry.

The global `prometheus_client.REGISTRY` would raise "Duplicated timeseries" the second time a test process calls `create_app()`, and counts would leak from one test into the next. With one app per process in production, the result is the same. Process collectors (CPU, memory) are not added. They are out of scope, and the container's memory limit is already visible to Docker.

`prometheus-client` is pinned in the `requirements.txt` of core, ticketing and notification, to the latest release at implementation time. One process per container with threads needs no multiprocess mode (the client is thread-safe).

### TD-003: Scrape jobs named after the components

**Requirements:** NFR-OBS-02, NFR-DAT-01.

```yaml
- job_name: core
  static_configs: [{targets: ["core:8000"]}]
- job_name: ticketing
  static_configs: [{targets: ["ticketing:8001"]}]
- job_name: notification
  static_configs: [{targets: ["notification:8002"]}]
```

They use the global 15 s interval and 10 s timeout, and the existing 7-day retention flag. The `job` label is the component name, so dashboard and alert queries group `by (job)`, and `up{job="core"}` is the service's health. Compose service names resolve the same way on the VM, so one file covers both environments.

Alternative: one job `backends` with three targets and a relabelled `component` label. Rejected because it adds relabelling for the same outcome, and `job` is what `up` already carries.

### TD-004: The web proxy answers 404 for the metrics paths

**Requirements:** NFR-SEC-05.

`web/nginx.conf` gains, before the proxy locations:

```nginx
location ~ ^/api/(core|ticketing|notification)/metrics/?$ {
    return 404;
}
```

A regex location takes precedence over the plain prefix locations `/api/core/` and the others. nginx decodes and merges slashes in the URI before it matches, so `/api/core//metrics` and `/api/core/%6Detrics` are blocked too. `404` (not `403`) gives a public client no sign that the endpoint exists. A static test checks the rule in `web/nginx.conf`, and the development deploy check in CI runs `curl` against the real proxy (`:8080`) to check that the status is 404.

Alternatives:
- **Serve metrics on a second, internal-only port:** that means a second server per process, which is more code and more Compose ports than one nginx rule.
- **Authenticate `/metrics`:** Prometheus would need a credential to inject, for data that only has to stay inside the network.

### TD-005: Services dashboard as a committed JSON file

**Requirements:** NFR-OBS-02.

`infra/observability/grafana/dashboards/services.json`, `uid: "services"`, title `Services`, data source uid `prometheus`. The existing provider loads it, so no provisioning change is needed. Panels (time series unless noted, each `by (job)`, over the dashboard's `$__rate_interval`):

| Panel | Query sketch |
|---|---|
| Up (stat, one per service) | `up{job=~"core\|ticketing\|notification"}` |
| Requests per second | `sum by (job) (rate(http_requests_total{job=~"..."}[$__rate_interval]))` |
| 4xx per second | same, with `status=~"4.."` |
| 5xx per second | same, with `status=~"5.."` |
| p95 latency | `histogram_quantile(0.95, sum by (job, le) (rate(http_request_duration_seconds_bucket{job=~"..."}[$__rate_interval])))` |

A test in `tests/test_observability_config.py`, like the Broker one, checks: the `uid`, a query for each of the five panels, that every query is grouped by `job` over the three components, and that the data source uids are provisioned ones. Before committing, the dashboard is opened once in a running stack, and a screenshot goes into the change folder as evidence, as #141 did.

### TD-006: `ServiceErrorRate` alert

**Requirements:** NFR-OBS-05.

```yaml
- alert: ServiceErrorRate
  expr: |
    sum by (job) (rate(http_requests_total{job=~"core|ticketing|notification", status=~"5.."}[2m]))
      / sum by (job) (rate(http_requests_total{job=~"core|ticketing|notification"}[2m]))
      > 0.05
  for: 5m
  labels: {severity: warning}
  annotations:
    summary: "{{ $labels.job }}: {{ $value | humanizePercentage }} of requests returned 5xx for 5 minutes"
    runbook: "docs/service-operations.md#serviceerrorrate"
```

- **5% for 5 minutes:** a single failed dependency call or a deploy restart does not page anyone, and a broken database or a crash loop does.
- **2-minute rate window** (changed from 5 minutes during implementation, approved by the change author on 2026-12-10): the window drags a burst along for its own length. With `[5m]`, a 2-minute burst of 5xx stays above 5% for about 5.5 minutes and fires, which contradicts the spec's short-burst scenario (`alerts.test.yml` shows it firing at 9m30s with `[5m]`). With `[2m]` it stays above for about 3.5 minutes, under `for: 5m`, and sustained errors still fire after about 5.5 minutes. Eight 15 s samples per window are enough for `rate()`.
- **No traffic:** 0/0 is NaN, which is never `> 0.05`, so a backend with no traffic does not fire.
- **4xx:** not counted, because they are client errors.

It is added to `alerts.yml` in a new group `services` next to `broker`. Alertmanager's existing route and email receiver deliver it, with no configuration change. `alerts.test.yml` gains one case per spec scenario: sustained 10% 503s (fires), a 2-minute burst (does not fire), only 4xx (does not fire), and no traffic (does not fire).

### TD-007: `/metrics` in the OpenAPI contracts, tagged `runtime`

**Requirements:** NFR-COM-03, NFR-MNT-02.

`/metrics` is added to `contracts/openapi/{core,ticketing,notification}-v1.yaml` with `tags: [runtime]`, `x-implemented: true`, and a `200` response with content `text/plain` (the Prometheus exposition format), next to `/health` and `/version`. Its description says it is internal and not routed by the web proxy. It is an additive change: no consumer of the existing paths is affected.

### TD-008: Record the new observability path in ADR-014

ADR-014 already decided on Prometheus as the project's metrics store, and the components' own metrics as its next step ("Core, ticketing and notification can add theirs later to the same stack"). This change adds no technology beyond a client library for that same stack, and no project-wide decision, so it needs no new ADR. ADR-014's table of observability paths gains a row: `prometheus -> core, ticketing, notification` (`/metrics`, pull). That path carries metrics only, so the rule on application paths in `openspec/config.yaml` still holds.

### Interactions

| From -> to | Sync/async | Contract | Timeout and retries | When the target is down | Duplicates |
|---|---|---|---|---|---|
| prometheus -> core, ticketing, notification `/metrics` | Sync pull. The services already serve HTTP, so they push nothing (NFR-COM-04) | `contracts/openapi/<component>-v1.yaml` `/metrics` | 10 s scrape timeout, next attempt in 15 s | `up=0`. The dashboard shows the service as down, and the other services are unaffected (NFR-COM-05) | Not applicable: counters are read, never written by the scraper (NFR-COM-06) |
| prometheus -> alertmanager | Unchanged from #141 | — | — | — | — |

No operation spans components, so there is no consistency mechanism to state (NFR-COM-07).

### Data

| Data | Owner | Storage | Lifecycle and retention |
|---|---|---|---|
| Request counters and histograms | Each backend process | Memory only | Reset at each restart. Prometheus's `rate()` handles counter resets |
| Collected samples | Prometheus | Existing `prometheus-data` volume | 7 days, the existing `--storage.tsdb.retention.time` (NFR-DAT-01) |

There is no database migration. About 30 routes × 3 methods at most × about 8 status codes × 12 histogram series per backend, at most a few thousand series in total. That is well within Prometheus's 512 MB limit.

## Risks / Trade-offs

- **[`/metrics` is still reachable on the host ports `8000`–`8002`]** → Compose already publishes those ports for `/health` and `/version`, and the deploy job uses them. The VM is behind the university network. The metrics have only route templates, methods, status codes and durations: no ids, tokens or personal data. The team decided not to close them, because the VM is reachable only through the VPN (Open Questions).
- **[Label cardinality grows with routes]** → Labels use route templates only. Unmatched paths share `unmatched`, so a scan of random URLs adds one series, not thousands.
- **[A bug in the hook breaks every backend at once, because the hook is shared]** → Recording is wrapped so that an error is logged and the response is returned unchanged. Unit tests cover 2xx, 4xx, unhandled 500 and unmatched paths. The full component test suites run with the hook installed.
- **[The healthcheck and scrape traffic hide real traffic]** → `/health`, `/version` and `/metrics` are not counted.
- **[p95 from buckets is approximate]** → The bucket bounds sit at the latency targets (TD-001), which is where accuracy matters.

## Migration Plan

1. Merge to `main`. The deploy job rebuilds core, ticketing, notification and web, and Prometheus and Grafana pick up their files when they are recreated. No `.env` change and no migration.
2. Verify: Grafana → Services shows three `up` services and traffic after a few requests. On the VM, `curl -s -o /dev/null -w '%{http_code}' http://localhost:8080/api/core/metrics` prints `404`.
3. Rollback: the ADR-006 path redeploys the previous commit. No data is written outside Prometheus, so there is nothing to restore. The Services dashboard disappears with the file, and old samples expire after 7 days.

## Open Questions

None. Resolved on 2026-12-10:

- **Firewall for the host ports `8000`–`8002`:** not needed, the team decided. The VM's own network settings already protect it, and it can be reached only through the university VPN. `/metrics` stays reachable on those ports from inside that network, like `/health` and `/version`. The public web proxy blocks it (TD-004).
