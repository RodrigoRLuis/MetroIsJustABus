# Design

## Context

See proposal.md, "Why". Current state:

- `alertmanager` (`prom/alertmanager:v0.35.1`) reads `/etc/alertmanager/alertmanager.yml`, which Compose renders
  from the `alertmanager-config` entry under `configs:` in `docker-compose.yml` (add-broker-observability TD-004).
  The receiver `team-email` uses the default email template, with no `templates:` and no `html:`.
- The default email body links "View in Alertmanager" through the template `__alertmanagerURL`
  (`{{ .ExternalURL }}/#/alerts?receiver=...`) and each alert's "Source" to `{{ .GeneratorURL }}`, used directly.
  Without `--web.external-url`, `.ExternalURL` is `http://<container hostname>:9093`. Prometheus has none either,
  so `generatorURL` is `http://<container hostname>:9090/graph?...`.
- Grafana (`grafana/grafana:13.3.3`) publishes `${GRAFANA_PORT:-3000}` and has an Alertmanager data source with uid
  `alertmanager`, and the dashboards `broker` and `services` with fixed uids (add-broker-observability TD-006).
- The alert rules (`infra/observability/prometheus/alerts.yml`) give every alert `annotations.summary` and
  `annotations.runbook`, a repository path such as `docs/broker-operations.md#brokerdown`. `ServiceErrorRate` is the
  only service alert; the others are broker alerts.
- CI checks Prometheus with `promtool` but does not check the Alertmanager configuration. The production deploy runs
  `docker compose --env-file .env up --build -d --remove-orphans`, and the runbook says a plain `up -d` does not
  notice a change in the rendered configuration.

## Goals / Non-Goals

**Goals:**

- Every link in an alert email, including in resolution notices, opens Grafana at `GRAFANA_URL`.
- A missing `GRAFANA_URL` never stops Alertmanager or the deploy.
- The rendered configuration and templates are checked in CI, and a deploy applies a changed configuration.

**Non-Goals:**

- Publishing Alertmanager or Prometheus, or putting them behind a proxy (ADR-014 keeps them internal).
- Changing the alert rules, the routing or the SMTP settings.
- Grafana-managed alerts or Grafana contact points.
- A plain-text email part: the default configuration sends HTML only, and that stays.

## Decisions

### TD-001: `GRAFANA_URL`, rendered by Compose with a local default

**Requirements:** NFR-DEP-05, NFR-OBS-05.

A new variable, `GRAFANA_URL`, holds Grafana's address as the team reaches it, with no trailing slash (for example
`http://<vm>:3000`). Compose interpolates it as `${GRAFANA_URL:-http://localhost:3000}`, like the `ALERT_*` values: a
missing value gives links to the local host and never a failed `up` (Invariant 7). `:?` is not used, unlike
`GRAFANA_ADMIN_PASSWORD`, because a wrong link is harmless while a missing admin password would publish a known
login. `.env.example` lists it with a dummy value. The VM's `.env` gets the team's address.

Alternatives: deriving the address from `GRAFANA_PORT` and the host name (the containers do not know the address
the team uses over the VPN); a required variable (`:?`), which would fail the deploy over a link.

### TD-002: An email body of the project's own, in a committed template file

**Requirements:** NFR-OBS-05.

`infra/observability/alertmanager/email.tmpl` defines `email.metro.html`, a short HTML body. Per alert it shows the
status (firing or resolved), `annotations.summary`, `annotations.runbook` as text, and a link to the dashboard for
that alert: `<GRAFANA_URL>/d/services` for `ServiceErrorRate`, `<GRAFANA_URL>/d/broker` for every other alert. At
the top, a button opens the alert list: `<GRAFANA_URL>/alerting/groups?alertmanager=Alertmanager`. The same file
redefines `__alertmanagerURL` to that alert list, so any default template that uses it, such as a future text part,
also points at Grafana. The receiver sets `html: '{{ template "email.metro.html" . }}'`. The body uses no
`GeneratorURL` and no `ExternalURL`.

The alert list's `alertmanager` parameter is the Grafana data source's **name**, `Alertmanager`, not its uid.
Revised on 2026-12-11 with the team, after task 4.1: the issue's `?alertmanager=alertmanager` (the uid) opens the
page with Grafana's own, empty Alertmanager selected; Grafana 13.3.3 matches the parameter to the name, case
sensitive. `test_nfr_obs_05_alert_list_link_names_the_provisioned_data_source` ties the link to the name in
Grafana's provisioning, so renaming the data source fails the test instead of the emails.

The issue left a choice: this body, or dropping the "Source" link. Overriding `__alertmanagerURL` alone is not
enough, because the default body uses `GeneratorURL` directly. Dropping the link would mean copying the default
body (about 400 lines of HTML and CSS) to remove one line. A short body is less to maintain and gives the reader a
path to the data behind the alert.

Alternatives: `--web.external-url` on Alertmanager (rejected in the issue: it also moves Alertmanager's own routes,
breaking its healthcheck and Prometheus's connection to it); `--web.external-url` on Prometheus (`generatorURL`
would then point at Grafana's host with a Prometheus path, which Grafana does not serve); linking to Grafana's
Explore with the alert's query (long URLs, and the query alone does not tell the reader what to do).

### TD-003: The URL reaches the template through a second rendered file

**Requirements:** NFR-DEP-05.

Alertmanager templates cannot read the environment or values from its configuration. Compose therefore renders a
second `configs` entry, `alertmanager-grafana-url`, whose content is one line,
`{{ define "metro.grafanaURL" }}${GRAFANA_URL:-http://localhost:3000}{{ end }}`, mounted at
`/etc/alertmanager/templates/grafana-url.tmpl`. The committed `email.tmpl` is mounted read-only into the same folder,
and the rendered configuration loads `templates: ['/etc/alertmanager/templates/*.tmpl']`. `email.tmpl` builds every
link from `{{ template "metro.grafanaURL" . }}`. The body stays in a readable file under version control, and only
the address is rendered.

Alternatives: rendering the whole body inside `docker-compose.yml` (a page of HTML in the Compose file, where
every `$` needs escaping); a shell entrypoint that substitutes the URL (rejected for the same reasons as in
add-broker-observability TD-004).

### TD-004: CI checks the rendered configuration with `amtool`

**Requirements:** NFR-OBS-05, NFR-DEP-06.

A CI step after the `promtool` step renders the Compose configuration with `.env.example`
(`docker compose --env-file .env.example config --format json`), writes the two rendered `configs` contents to a
temporary folder next to a copy of `email.tmpl`, and runs `amtool check-config` from the image named in
`docker-compose.yml`, with the templates' path mapped to that folder. `check-config` parses the configuration and
the templates, so a syntax error fails the run before any deploy. The pytest checks in
`tests/test_observability_config.py` cover the content: the template is loaded, every link starts with the
rendered URL, and there is no `GeneratorURL` or `ExternalURL`.

Alternative: relying on Alertmanager failing to start in the development deployment (later, slower to read, and a
bad template only fails when an email is rendered, not at startup).

### TD-005: The deploy recreates Alertmanager

**Requirements:** NFR-DEP-06, NFR-OBS-05.

`up -d` does not recreate a container when only a rendered `configs` content changes, so after a deploy the VM
would keep the old configuration. The production deploy runs, after a successful `up` and before the probes,
`docker compose --env-file .env up -d --no-deps --force-recreate alertmanager`. Its data (silences and the
notification log) is in the `alertmanager-data` volume, so a recreate loses nothing and does not resend emails.
The rollback path does the same after its own `up`, as a non-fatal step, because a rollback target from before
the observability stack defines no `alertmanager`. Implementation first checks on a local stack whether `up -d`
recreates Alertmanager on a changed `GRAFANA_URL` with the Compose version in use; if it does, this step is still
kept, because the VM's Compose version may differ, and the review records the result.

Alternatives: `--force-recreate` for the whole `up` (restarts every service on every deploy); a manual step in the
runbook (easy to forget, and the runbook already shows it was needed).

## Risks / Trade-offs

- [Grafana's alert list URL format changes in a later Grafana version] → The link is checked by hand on the local
  stack in the image version pinned in `docker-compose.yml`, and an image bump is a reviewed change.
- [A wrong `GRAFANA_URL` on the VM gives dead links] → After the merge, @RodrigoRLuis sends the runbook's test alert
  on the VM and opens the links over the VPN. The runbook describes the check.
- [The project's body shows less than the default one (no label table)] → It shows the summary and the runbook
  section, which the runbook needs; the full labels are in Grafana's alert list, one click away.
- [Recreating Alertmanager on every deploy delays a pending group notification] → The notification log in the
  volume keeps its state; at worst a group waits `group_wait` (30 s) again.
- **Rollback:** reverting the merge restores the default body. The deploy's rollback path recreates Alertmanager
  with the previous commit's configuration (TD-005). `GRAFANA_URL` left in the VM's `.env` is ignored by older
  commits.
