# Review: link-alert-emails-to-grafana

## 1.1 Facts the design relies on

- **Claim:** design.md's Context holds: the current email's links point at the containers' hostnames on 9093 and
  9090; Grafana 13.3.3 serves the alert list of the Alertmanager data source and the `broker` and `services`
  dashboards; `docker compose up -d` does not recreate `alertmanager` when only its rendered configuration changes.
- **Setup:** a throwaway project `alert-links` from `main` (`8e116ab`): `alertmanager`, `grafana` (published on
  `127.0.0.1:23300`) and a Mailpit catcher of its own (`mailcatch`, API on `127.0.0.1:28025`), with the
  `.env.example` values except `ALERT_SMTP_HOST=mailcatch:1025`, an empty SMTP user and password, and
  `ALERT_SMTP_REQUIRE_TLS=false`.
- **Commands and results:**
  - `amtool alert add DeliveryTest ...` (the runbook's test alert): exit 0. The caught email's links:
    `View in Alertmanager` → `http://2c54faf2560f:9093/#/alerts?receiver=team-email`, and a footer link not named in
    the issue, `Sent by Alertmanager` → `http://2c54faf2560f:9093`. The runbook's alert has no `generatorURL`, so
    that email has no "Source" link.
  - `amtool alert add SourceTest ... --generator-url='http://44f9cc8638cd:9090/graph?g0.expr=up'`, the form
    Prometheus produces: the email adds `Source` → that URL. On the `obs-local` stack (read only),
    Prometheus's `/api/v1/status/flags` gives `web.external-url = ''`, so its `generatorURL` uses its container's
    hostname, `44f9cc8638cd`.
  - Grafana, signed in as `admin`: `/alerting/groups?alertmanager=alertmanager`, `/d/broker` and `/d/services`
    answer 200; `/api/dashboards/uid/broker` and `/api/dashboards/uid/services` return the dashboards `Broker` and
    `Services`; `/api/alertmanager/alertmanager/api/v2/alerts/groups`, the data Grafana's alert list reads, lists
    `DeliveryTest` and `SourceTest`. Grafana is a single-page application that answers 200 on any route, so whether
    the page shows the list is checked in a browser in 4.1.
  - `docker compose version`: 5.6.0. With `ALERT_EMAIL_TO` changed in the env file, `up -d --no-deps alertmanager`
    printed `Running`, kept the same container id, and the rendered file still had the old address
    (`grep -c changed@example.org` → 0, exit 1). `up -d --no-deps --force-recreate --wait alertmanager` gave a healthy
    container with the new address (count 1), and `/alertmanager` still holds `nflog` and `silences`.
- **Exit code:** as listed.
- **Verdict:** PASS. One addition to the design: the default body's footer "Sent by Alertmanager" also points at
  Alertmanager; the project's body (TD-002) has no such link, so it needs no change in the plan.
- **Correction from 4.1:** the HTTP 200 of `/alerting/groups?alertmanager=alertmanager` did not prove the page:
  in a browser it shows Grafana's own, empty Alertmanager. The parameter is the data source's name,
  `Alertmanager`; TD-002 was revised with the team (see 4.1).

## 2.1 Tests first

- **Claim:** the new tests fail for the missing configuration, not for an error in the test.
- **Command:** `python -m pytest tests/test_observability_config.py -k "grafana or project_template or dummy_values"`
  before any configuration change.
- **Exit code:** 1. `4 failed, 1 passed`: `GRAFANA_URL` missing from `.env.example`; the rendered configuration has no
  `templates:`; `infra/observability/alertmanager/email.tmpl` does not exist (`FileNotFoundError`);
  `configs.alertmanager-grafana-url` does not exist (`KeyError`).
- **Verdict:** PASS.

## 2.2 Configuration and template

- **Claim:** `GRAFANA_URL` is in `.env.example` with a dummy value; Compose renders it into
  `/etc/alertmanager/templates/grafana-url.tmpl` with the local default; the rendered configuration loads the
  templates and the receiver uses `email.metro.html`; `email.tmpl` builds every link from the rendered address.
- **Commands:**
  - `python -m pytest tests/test_observability_config.py`: exit 0, `17 passed`. One fix was in the test, not
    the configuration: the first `href` regex stopped at the quotes inside `{{ template "metro.grafanaURL" . }}`,
    so it read every link as `{{ template `. The regex now takes a leading template call as part of the link; it
    finds the three links of the template.
  - `docker compose --env-file .env.example config -q`: exit 0. With `GRAFANA_URL=` empty, the rendered file is
    `{{ define "metro.grafanaURL" }}http://localhost:3000{{ end }}`.
  - `python -m ruff check tests/test_observability_config.py`: exit 0.
  - `python -m pytest tests/ -m "not integration and not system"`: exit 1, `597 passed, 1 failed`. The failure,
    `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`, also fails on `main` on this Windows
    machine (the CI step's `openssl` pipeline) and passes in CI; it is unrelated to this change.
  - On the throwaway stack with `GRAFANA_URL=http://127.0.0.1:23300`: `up -d --no-deps --force-recreate --wait
    alertmanager` gave a healthy container; `amtool check-config /etc/alertmanager/alertmanager.yml` inside it: exit
    0, `SUCCESS`, `1 templates`; the rendered file holds `http://127.0.0.1:23300`.
- **Verdict:** PASS.

## 3.1 CI checks the rendered Alertmanager configuration

- **Claim:** the step `Check Alertmanager config and templates (amtool)`, right after the `promtool` step in
  `backend-quality-and-tests`, renders the configuration with `.env.example` and fails on a broken template.
- **Commands:**
  - The step's `run` script, read from `.github/workflows/ci-cd.yml` and run with bash and a scratch
    `RUNNER_TEMP`: exit 0, `Checking '/etc/alertmanager/alertmanager.yml' SUCCESS`, `1 receivers`, `1 templates`.
  - The same rendered folder with `{{ end }}` broken on one line of a scratch copy of `email.tmpl` (then deleted):
    exit 1, `FAILED: template: email.tmpl:10: unexpected "{" in end`.
  - `python -m pytest tests/test_deployment_config.py -k "not key_step_exports"`: exit 0, `21 passed`, including
    `test_nfr_obs_05_ci_checks_alertmanager_config` (the step, its position and its commands).
- **Verdict:** PASS. The step's run on a GitHub runner is in the PR's CI run.

## 3.2 The deploy recreates Alertmanager

- **Claim:** the production deploy recreates `alertmanager` after a successful `up` and before the probes; the
  rollback does the same after its own `up`, without failing; a changed `GRAFANA_URL` reaches Alertmanager.
- **Commands:**
  - `test_nfr_dep_06_deploy_recreates_alertmanager`: passes (the release chain is `up`, recreate, `probe`; the
    rollback recreate, with `|| true`, comes after the rollback `up` and before its probe).
  - `test_nfr_obs_04_production_deploy_removes_renamed_services` now expects 5 `up` commands, not 3, and splits
    commands on `&&` as well as `||`, so that each command in the release chain is checked on its own; every one
    has `--remove-orphans`. The stub-driven deploy tests (`test_nfr_dep_06_failed_compose_up_rolls_back` and the
    others) pass unchanged.
  - On the throwaway stack, with `GRAFANA_URL` changed to `http://changed.example.org:3000` in the env file: after
    `up -d --no-deps alertmanager grafana mailcatch`, the rendered file in the container still held
    `http://127.0.0.1:23300`; after `up -d --no-deps --force-recreate --remove-orphans alertmanager`, it held
    `http://changed.example.org:3000`.
- **Verdict:** PASS.

## 4.1 End to end on a local stack

- **Claim:** a test alert's email has a button that opens the alert list in the local Grafana with the alert in
  it, and a link to the matching dashboard; the resolution notice carries the same links; with `GRAFANA_URL`
  unset, Alertmanager is healthy and the links use `http://localhost:3000`.
- **Setup:** the throwaway project of 1.1, with `GRAFANA_URL=http://host.docker.internal:23300`: an address that
  both the host and a container reach, so the links were opened as written. Alertmanager recreated
  (`up -d --no-deps --force-recreate --wait alertmanager`), Mailpit emptied, then `DeliveryTest` (the runbook's
  test alert) and a `ServiceErrorRate`-named test alert sent with `amtool alert add ... --end=<+4 min>`.
- **Browser check:** `check-links.js` (Playwright 1.65.2, in the project's `mcr.microsoft.com/playwright:v1.65.2-noble`
  image) signs in to Grafana as `admin`, opens each caught email (`/view/<id>.html`) and then every distinct link in
  them, and records the page.
- **First run, before the fix:** the button `.../alerting/groups?alertmanager=alertmanager` opened "Active
  notifications" with **Grafana's own Alertmanager** selected and "No results." With `alertmanager=Alertmanager`
  (the data source's name) the page selected the `Alertmanager` data source and listed `DeliveryTest`, "Delivered
  to team-email". TD-002 was revised with the team: the link uses the name, and
  `test_nfr_obs_05_alert_list_link_names_the_provisioned_data_source` ties it to Grafana's provisioning. On the
  template with the old value, that check gives `['alertmanager', 'alertmanager']`, not the name, so it fails.
  `tests/test_observability_config.py`: `18 passed`; ruff clean.
- **Run after the fix** (`[FIRING:1] ServiceErrorRate`, `[FIRING:1] DeliveryTest`), exit 0:
  - `.../alerting/groups?alertmanager=Alertmanager` → "Active notifications - Alerting - Grafana", Alertmanager
    chooser `Alertmanager`, shows `DeliveryTest` and `ServiceErrorRate` (screenshot `grafana-alert-list.png`).
  - `.../d/services` → `/d/services/services`, "Services - MetroIsJustABus - Dashboards - Grafana".
  - `.../d/broker` → `/d/broker/broker`, "Broker - MetroIsJustABus - Dashboards - Grafana".
  - The `ServiceErrorRate` email links to the Services dashboard and `DeliveryTest`'s to the Broker dashboard; no
    email contains `:9093` or `:9090` (screenshot `alert-email.png`).
- **Resolution:** `[RESOLVED] ServiceErrorRate` and `[RESOLVED] DeliveryTest` arrived at 16:56:47 UTC with the same
  two links each, and no `:9093` or `:9090`.
- **`GRAFANA_URL` unset:** the line removed from the env file; `up -d --no-deps --force-recreate --wait alertmanager`:
  exit 0, healthy; the next `DeliveryTest` email links to `http://localhost:3000/alerting/groups?alertmanager=Alertmanager`
  and `http://localhost:3000/d/broker`.
- **Seen on the way:** the runbook's `DeliveryTest`, sent again with the same labels after a recreate, was not
  emailed again: the notification log in the volume had it already (as TD-005 expects). `amtool alert add` with
  only `--end` sets `startsAt` equal to `endsAt`, which is why the emails show that time as "Started"; the
  template prints `startsAt` as Alertmanager has it.
- **Verdict:** PASS.

## 4.2 Runbook and ADR-014

- **Claim:** `docs/broker-operations.md`, "Testing alert delivery", says what the links open, that they use
  `GRAFANA_URL` and what happens without it, and that the deploy now recreates Alertmanager; ADR-014 records
  `GRAFANA_URL` and that the email links go through Grafana; the section's commands run as written.
- **Commands** (the section's commands with `dc` pointed at the throwaway project):
  - `dc up -d --no-deps --force-recreate alertmanager`: exit 0.
  - `dc exec alertmanager amtool alert add DeliveryTest severity=warning --annotation=... --alertmanager.url=...`:
    exit 0; `[FIRING:1] DeliveryTest (warning)` caught.
  - `dc logs --tail 20 alertmanager`: after a sent email, no line about it. The section's comment said the log shows
    `"Notify success"`; Alertmanager 0.35.1 logs no success at its default level (`grep -i notif` → nothing). The
    comment now says the log shows the SMTP error, if any. Checked with `ALERT_SMTP_HOST=nosuchhost:1025`: the log
    has `level=WARN ... msg="Notify attempt failed, will retry later" ... receiver=team-email`.
- **Drift found and fixed in the section this task covers:** the "Notify success" comment (above), present since
  add-broker-observability. A sentence I first added, that the same test alert is not emailed again within 4 hours
  after a recreate, did not hold in this run (the plain `DeliveryTest` was emailed again), so it was removed rather
  than kept unverified.
- **Verdict:** PASS.

## 5.1 Summary

- **Final checks** (working tree on `fix/link-alert-emails-to-grafana`, from `8e116ab`):
  - `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`: exit 0.
  - `python -m pytest tests/ -m "not integration and not system"`: exit 1, `600 passed, 1 failed`; the failure is
    `test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it`, which fails on this Windows machine without
    this change too (2.2) and passes in CI.
  - `docker compose --env-file .env.example config -q`: exit 0.
  - `openspec validate link-alert-emails-to-grafana --strict`: exit 0, "Change 'link-alert-emails-to-grafana' is
    valid".

| Claim | Evidence | Verdict |
|---|---|---|
| 1.1 Facts of the design's Context (links to 9093 and 9090, Grafana routes, `up -d` keeps the old configuration) | 1.1, corrected by 4.1 | PASS |
| 2.1 Tests written first and failing for the missing configuration | 2.1 | PASS |
| 2.2 `GRAFANA_URL`, rendered URL file, templates loaded, project email body | 2.2 | PASS |
| 3.1 CI checks the rendered configuration and templates with `amtool` | 3.1 | PASS; its first run on a GitHub runner is in the PR's CI |
| 3.2 Deploy and rollback recreate Alertmanager | 3.2 | PASS |
| 4.1 Email links open Grafana's alert list and the right dashboard, on firing and resolution; default without `GRAFANA_URL` | 4.1 | PASS |
| 4.2 Runbook and ADR-014 | 4.2 | PASS |
| Spec "Button opens the alert list" | 4.1 | PASS |
| Spec "Each alert links to its dashboard" | 4.1, 2.2 (`test_nfr_obs_05_alert_email_links_open_grafana`) | PASS |
| Spec "Resolution notice" | 4.1 | PASS |
| Spec "Address not configured" | 4.1, 2.2 (`test_nfr_dep_05_grafana_url_rendered_with_local_default`) | PASS |
| Spec "Address changed and deployed" | 3.2 (the deploy's commands put the new address in Alertmanager), 4.1 (emails follow the rendered address; a recreate kept the notification log, so the same alert was not emailed again), 1.1 (`nflog` and `silences` kept in the volume) | PASS |
| Spec "Invalid alert email configuration" | 3.1 (a broken template: `amtool` exit 1, `FAILED: template: email.tmpl:10: unexpected "{" in end`); the step is in `backend-quality-and-tests`, which `container-build-and-deploy-check` needs, and `deploy-production` needs that job; CI run 48835435600 on `a12d02b`: the step and every job `success` | PASS |
| On the VM, the button opens Grafana over the VPN (issue #190, "Done when") | none yet | DEFERRED |

- **DEFERRED:** the check on the production VM. It needs the merge, the deploy, and `GRAFANA_URL` set in the VM's
  `.env`, which only the team can do. Follow-up: after the merge, @RodrigoRLuis sets `GRAFANA_URL`, sends the
  runbook's test alert on the VM, and confirms over the VPN that the button opens the alert list with the test alert
  in it and that the dashboard link opens the Broker dashboard.
- **Change to the plan, agreed with the team on 2026-12-11:** the alert list's parameter is the data source's name,
  `Alertmanager`, not the uid in the issue (TD-002, 4.1).
- **Review on PR #191 (2026-12-11):** NFR-DEP-06 was claimed by TD-004, TD-005, tasks 3.1 and 3.2 and the commits,
  but missing from the proposal's requirements line and from the spec. It was added to both: the requirement's
  `Implements:` line now cites it, with the scenarios "Address changed and deployed" and "Invalid alert email
  configuration", whose evidence is above. `openspec validate link-alert-emails-to-grafana --strict`: exit 0.
- **Requirements delivered:** NFR-OBS-05, NFR-DEP-05, NFR-DEP-06.
