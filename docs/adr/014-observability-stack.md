# ADR-014: Self-Hosted Observability Stack on the Production VM

- Status: Proposed
- Date: 2026-12-09
- Number: written as ADR-010; renumbered on 2026-12-09, because `main` has 010 to 013 (012 came with #131)
- Resolves: the open decision "production observability stack" in `openspec/config.yaml`
- Change: `add-broker-observability` (issue #66, FEAT-BRK-04), design TD-001 to TD-009
- Extended by: ADR-016 (the broker moves to an internal network that Prometheus joins)

## Context

NFR-OBS-01 asks for logs collected centrally, NFR-OBS-02 for metrics shown in dashboards, and NFR-OBS-05 for alerts
on failure conditions. Until this change, logs stayed in each container's Docker log, no metric was collected,
and nothing raised an alert. Production is one VM running the whole Compose stack (ADR-006), behind the university
network, with secrets only in its `.env` (ADR-008).

On 2026-12-08 the team decided to run the stack on the VM instead of an external service, and to send alerts by
email. The first metrics are the broker's (issue #66). Core, ticketing and notification can add theirs later to the
same stack.

## Decision

1. **Services:** `prometheus` (metrics and alert rules), `alertmanager` (email delivery), `grafana` (dashboards),
   `loki` (log store) and `alloy` (log collector) run as Compose services next to the application, with pinned
   image tags, `restart: unless-stopped`, healthchecks, named volumes and memory limits (about 1.6 GB in total).
   Their configuration is versioned in `infra/observability/`.
2. **Metrics:** Prometheus scrapes RabbitMQ's built-in `rabbitmq_prometheus` endpoint every 15 s and keeps 7 days.
3. **Alerts:** alert rules are Prometheus rules, unit-tested in CI with `promtool test rules`. Alertmanager sends
   them, and their resolution, to the team's email. Its SMTP settings come from the environment, and the password
   is a Compose secret. Every link in an alert email opens Grafana, at `GRAFANA_URL` (Grafana's address as the team
   reaches it, default `http://localhost:3000`): the alert list of the `Alertmanager` data source and the alert's
   dashboard, because Alertmanager and Prometheus publish no port (link-alert-emails-to-grafana).
4. **Logs:** Alloy reads the logs of every container through the Docker socket and ships them to Loki, labelled by
   Compose service, and Loki keeps them for 7 days. Docker's own logs are unchanged, so `docker compose logs` still
   works when Loki is down.
5. **Access:** only Grafana publishes a port (`GRAFANA_PORT`, default 3000), behind a login whose admin password
   comes from `GRAFANA_ADMIN_PASSWORD`. Prometheus, Alertmanager and Loki are reachable only inside the Compose
   network.
6. **Not a gate:** the observability services never gate a production deployment and never sit in the request or
   event path. Their failure only reduces visibility (Invariant 7).

### New communication paths

These paths carry metrics, logs and alerts only. They carry no application request or event, so the rule that
limits application paths (`openspec/config.yaml`, Architecture) is unchanged:

| From | To | Carries |
|---|---|---|
| prometheus | rabbitmq `:15692` | Broker metrics (pull). Prometheus is on both the application network and the internal `broker` network, the only non-client service there (ADR-016) |
| prometheus | alertmanager | Firing and resolved alerts |
| alertmanager | team SMTP server | Alert emails |
| alloy | Docker socket (read-only), loki | Container logs |
| grafana | prometheus, loki, alertmanager | Dashboard queries |
| prometheus | core, ticketing, notification `/metrics` | Request metrics (pull). Added by `add-service-request-metrics`; the web proxy does not route `/metrics` |

## Consequences

- The broker's queue depth, consumers, rates, alarms and dead-lettered messages are visible on one dashboard, and
  the team gets an email when one of the alert conditions holds.
- Every component's logs are searchable in one place, by service and by `correlation_id`.
- The VM runs five more containers. Memory limits cap them, so they cannot starve the application.
- **Security:** Alloy mounts the Docker socket read-only, but that still gives it what is effectively root access
  to the Docker host. That is acceptable for one VM the team controls, with a pinned official image and no
  published port. Reading `/var/lib/docker/containers` instead would need the same trust.
- Metrics and logs older than 7 days are lost. They are operational data, not business history.
- Before the first deploy with this stack, the VM's `.env` needs `GRAFANA_ADMIN_PASSWORD` and the `ALERT_*`
  values. Without the Grafana password, Compose refuses to start and the deploy rolls back (ADR-006).
  `GRAFANA_URL` should be set too; without it the alert emails' links point at `localhost` and do not open from
  the team's machines, but nothing fails.
- **Alert email in production (2026-12-11):** Alertmanager sends through DEI's mail server without a login,
  because the DEI helpdesk allows relaying from its internal network, and without TLS. The server's STARTTLS
  offers only DHE and RSA key exchange, which Go's TLS library no longer supports, so every TLS send fails in the
  handshake. Alerts therefore cross DEI's internal network unencrypted. They carry no credentials, and no
  password is stored on the VM. If DEI enables ECDHE ciphers, TLS can be required again with
  `ALERT_SMTP_REQUIRE_TLS=true`. The details are in the broker operations runbook.

## Alternatives

- **Hosted service (Grafana Cloud or similar):** rejected by the team. It adds an external account, outbound
  credentials and a dependency outside the project's control.
- **RabbitMQ Management UI plus a cron script:** no central logs, and alerting would be custom code to write and test.
- **Grafana-managed alerts instead of Prometheus rules and Alertmanager:** one container fewer, but the rules
  cannot be unit-tested offline. `promtool test rules` is the evidence that the alerts fire for the defined
  conditions.
- **Promtail, or the Docker Loki logging driver:** Promtail is end-of-life. The logging driver is a host plugin,
  so the setup is not reproducible from the repository, and it can block container logging while Loki is down.
