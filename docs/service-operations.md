# Service operations runbook

How to watch the traffic, errors and latency of core, ticketing and notification, and what to do when
`ServiceErrorRate` fires. The observability stack is described in [ADR-014](adr/014-observability-stack.md). Logging
in to Grafana, silencing an alert and testing alert delivery work as in
[broker-operations.md](broker-operations.md), and the commands below use its `dc` alias.

## Request metrics

Each backend serves `GET /metrics` in the Prometheus text format. A shared hook in
`shared/platform_common/metrics.py` records every request:

- `http_requests_total{route, method, status}`: requests answered.
- `http_request_duration_seconds{route, method, status}`: their duration, in buckets from 25 ms to 5 s.

`route` is the route template (`/api/v1/tickets/<ticket_id>`), never the raw path, so ids never become labels.
Paths that match no route share `route="unmatched"`. `/health`, `/version` and `/metrics` are not counted, so
healthchecks and scrapes don't hide the real traffic. Counts live in memory and restart from zero with the
process; Prometheus's `rate()` handles that.

Prometheus scrapes the jobs `core`, `ticketing` and `notification` every 15 s and keeps 7 days. The `job` label
is the component.

### Internal only

`/metrics` is for Prometheus on the Compose `app` network. The web proxy answers `404` for
`/api/{core,ticketing,notification}/metrics`, so it is not public (NFR-SEC-05). The backends' host ports
(`8000`–`8002`) still serve it, like `/health` and `/version`. The VM is reachable only through the university
VPN, so the team decided not to close those ports. To read a backend's metrics by hand:

```sh
curl -s http://localhost:8000/metrics | grep '^http_requests_total'
```

## Services dashboard

Grafana → MetroIsJustABus → **Services** (`/d/services`). It is provisioned from
`infra/observability/grafana/dashboards/services.json`, and edits made in the UI are not kept. Change the file
instead. Every panel has one series per service:

| Panel | Reading it |
|---|---|
| Service up | `DOWN` means Prometheus could not read that backend's `/metrics` on its last scrape: the container is stopped, restarting or not answering. `dc ps <service>`. |
| Requests per second | Real traffic. A drop to zero while the service is `UP` usually means the web proxy or the clients cannot reach it. |
| p95 latency | Compare with the targets: consultation 500 ms (NFR-PRF-01), validation 1 s (NFR-PRF-02). Database trouble shows up here first. |
| 4xx per second | Client errors (400, 401, 403, 404, 409, 422). Normal in small numbers. A burst of 401s after a deploy can mean a token-key mismatch. |
| 5xx per second | Server errors. 503 is `DEPENDENCY_UNAVAILABLE` (database down). 500 is a bug or a configuration error. |

## ServiceErrorRate

More than 5% of a backend's requests returned 5xx, measured over 2 minutes, for 5 minutes. A short burst of
errors, for example during a deploy, does not fire. The alert names the service in `job`.

1. Open the Services dashboard: is it one service or all three? All three at once points to something shared,
   such as the VM, Docker or a bad deploy (see "After a rollback" in [broker-operations.md](broker-operations.md)).
2. Find the failing route and status:

   ```sh
   curl -s http://localhost:8000/metrics | grep 'status="5'      # 8001 ticketing, 8002 notification
   ```

3. Read the errors in Grafana → Explore → Loki with `{service="core"} | json | level="ERROR"`. Each line has a
   `correlation_id`, and filtering on it (`| correlation_id="<id>"`) follows one request across services.
4. Mostly `503`: the service's database is down or unreachable.

   ```sh
   dc ps core-db
   dc logs --tail 100 core-db
   dc up -d core-db
   ```

   Mostly `500`: look at the stack trace in the logs, and roll back if the errors started with a deploy.

The alert resolves on its own once the error rate stays under 5%.
