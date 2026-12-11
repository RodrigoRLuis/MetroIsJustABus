## Why

Alert emails reach the team in production, but neither of their links opens. "View in Alertmanager" points at
Alertmanager's own address (the container's hostname, port 9093), and "Source" points at the alert's
`generatorURL` (Prometheus, port 9090). Neither port is published: under ADR-014 only Grafana is, and the team
reaches it over the DEI VPN. So someone who gets an email cannot get from it to the alert, which weakens the alerting
that NFR-OBS-05 asks for. Grafana already reads Alertmanager (data source uid `alertmanager`) and Prometheus, so it
can show both. Issue #190.

Requirements: NFR-OBS-05 (Should), NFR-DEP-05 (Must), NFR-DEP-06 (Must)

## What Changes

- A new environment variable, `GRAFANA_URL`: Grafana's address as the team reaches it (for example
  `http://<vm>:3000`). It is set in the VM's `.env` and listed in `.env.example` with a dummy value. When it is
  unset, it defaults to `http://localhost:3000`, so a missing value only gives wrong links, never a failed deploy
  (Invariant 7).
- Alert emails get a short email body of the project's own, in a template file loaded by Alertmanager. It replaces
  the default body and so drops its two links. For each alert it shows the status, the summary and the runbook
  section. It links to the alert list in Grafana (`<GRAFANA_URL>/alerting/groups?alertmanager=Alertmanager`) and to
  the matching dashboard: the services dashboard for `ServiceErrorRate`, the broker dashboard for every other alert.
  The issue left the choice between this body and dropping the link to the team; the body is chosen because it
  keeps a direct path from the email to the data behind the alert.
- The template also overrides `__alertmanagerURL`, so every other default template that uses it points at Grafana.
- Compose renders the URL into the Alertmanager configuration, like the `ALERT_*` values. Alertmanager's
  `--web.external-url` is not used: it also moves Alertmanager's own routes, which would break its healthcheck and
  Prometheus's connection to it.
- CI checks the rendered Alertmanager configuration and its templates with `amtool check-config`. The issue says
  this check "keeps passing in CI", but no such step exists today: CI runs only `promtool`. It is added here.
- The runbook's "Testing alert delivery" section describes the links, and ADR-014 records the new variable.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `service-observability`: adds the requirement that every link in an alert email opens in Grafana, at the
  address the team reaches, that a missing address never stops alerting or the deploy, and that a deploy applies
  a changed address and a pipeline check rejects an invalid alerting configuration.

## Impact

- **Owning component:** the observability stack (`alertmanager`, read by `grafana`), as in ADR-014. No application
  component (web, core, ticketing, notification) and no broker change.
- **Configuration:** `docker-compose.yml` (rendered Alertmanager configuration, a new rendered template file,
  Alertmanager mounts), a new `infra/observability/alertmanager/` folder for the email template, `.env.example`
  (`GRAFANA_URL`), and the VM's `.env` (set by the team, not in git).
- **Contracts, events, migrations:** none.
- **Tests:** `tests/test_observability_config.py` (template loaded, links built from `GRAFANA_URL`, default when
  unset, `.env.example` entry). A new CI step in `.github/workflows/ci-cd.yml` runs `amtool check-config`. Manual
  check on a local stack with a Mailpit catcher, as in add-broker-observability task 8.1.
- **Documentation:** `docs/broker-operations.md` ("Testing alert delivery"), `docs/adr/014-observability-stack.md`
  (the new variable). The issue points to a "Production: DEI's relay" section in `docs/broker-operations.md`; it is
  not on `main` yet, so this change does not depend on it.
- **Deployment:** a deploy recreates `alertmanager` with the new configuration. Before the first deploy, the team
  sets `GRAFANA_URL` in the VM's `.env`. After the merge, @RodrigoRLuis sends the runbook's test alert on the VM and
  confirms that the links open Grafana over the VPN.
