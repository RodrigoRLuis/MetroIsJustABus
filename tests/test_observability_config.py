"""Observability stack configuration checks that need no running containers.

Changes: add-broker-observability, add-service-request-metrics.
Requirements: NFR-OBS-01, NFR-OBS-02, NFR-OBS-05, NFR-SEC-02, NFR-DAT-01, NFR-AVL-02.
The alert rules themselves are unit-tested with `promtool test rules`
(infra/observability/prometheus/alerts.test.yml).
"""

import json
import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
OBSERVABILITY = REPO_ROOT / "infra" / "observability"
STACK = ("prometheus", "alertmanager", "grafana", "loki", "alloy")
APPLICATION = (
    "web",
    "core",
    "core-worker",
    "ticketing",
    "notification",
    "notification-worker",
    "rabbitmq",
)
QUEUES = tuple(
    f"{consumer}.core-events.v1{suffix}"
    for consumer in ("ticketing", "notification")
    for suffix in ("", ".retry", ".dlq")
)


def read_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def compose() -> dict:
    return read_yaml(REPO_ROOT / "docker-compose.yml")


def env_example() -> dict[str, str]:
    values = {}
    for line in (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            values[name.strip()] = value.strip()
    return values


def prometheus_config() -> dict:
    return read_yaml(OBSERVABILITY / "prometheus" / "prometheus.yml")


def alert_rules() -> dict[str, dict]:
    document = read_yaml(OBSERVABILITY / "prometheus" / "alerts.yml")
    return {rule["alert"]: rule for group in document["groups"] for rule in group["rules"]}


def label_regex(expr: str, label: str) -> re.Pattern:
    """The regex of `label=~"..."` in a PromQL expression, unescaped as PromQL does."""
    match = re.search(label + r'=~"((?:[^"\\]|\\.)*)"', expr)
    assert match, expr
    return re.compile(match.group(1).encode().decode("unicode_escape"))


def matching(pattern: re.Pattern) -> list[str]:
    return [queue for queue in QUEUES if pattern.fullmatch(queue)]


def test_nfr_sec_02_observability_variables_listed_with_dummy_values():
    env = env_example()
    for name in (
        "GRAFANA_PORT",
        "GRAFANA_ADMIN_PASSWORD",
        "ALERT_EMAIL_TO",
        "ALERT_EMAIL_FROM",
        "ALERT_SMTP_HOST",
        "ALERT_SMTP_USER",
        "ALERT_SMTP_PASSWORD",
        "ALERT_SMTP_REQUIRE_TLS",
        "GRAFANA_URL",
    ):
        assert name in env, name
    assert env["GRAFANA_URL"] == "http://grafana.example.org:3000"
    assert env["GRAFANA_ADMIN_PASSWORD"].startswith("replace-with-")
    assert env["ALERT_SMTP_PASSWORD"].startswith("replace-with-")
    for name in ("ALERT_EMAIL_TO", "ALERT_EMAIL_FROM", "ALERT_SMTP_USER"):
        assert env[name].endswith("@example.org"), name


def test_nfr_obs_02_prometheus_scrapes_broker_totals_and_queues():
    config = prometheus_config()
    jobs = {job["job_name"]: job for job in config["scrape_configs"]}

    totals = jobs["rabbitmq"]
    assert totals.get("metrics_path", "/metrics") == "/metrics"
    assert totals["static_configs"][0]["targets"] == ["rabbitmq:15692"]

    queues = jobs["rabbitmq-queues"]
    assert queues["metrics_path"] == "/metrics/detailed"
    assert queues["params"] == {
        "vhost": ["/"],
        "family": ["queue_coarse_metrics", "queue_consumer_count"],
    }
    assert queues["static_configs"][0]["targets"] == ["rabbitmq:15692"]

    assert config["global"]["scrape_interval"] == "15s"
    alertmanagers = config["alerting"]["alertmanagers"]
    assert alertmanagers[0]["static_configs"][0]["targets"] == ["alertmanager:9093"]


def test_nfr_dat_01_metrics_retained_seven_days():
    prometheus = compose()["services"]["prometheus"]
    assert "--storage.tsdb.retention.time=7d" in prometheus["command"]
    assert any(volume.startswith("prometheus-data:") for volume in prometheus["volumes"])


def test_nfr_obs_05_consumer_missing_covers_only_deployed_consumers():
    rules = alert_rules()
    assert set(rules) == {
        "BrokerDown",
        "BrokerResourceAlarm",
        "QueueGrowing",
        "ConsumerMissing",
        "DeadLetteredMessages",
        "ServiceErrorRate",
    }

    # Only notification consumes its queue until ticketing's consumer ships (#38).
    missing = label_regex(rules["ConsumerMissing"]["expr"], "queue")
    assert matching(missing) == ["notification.core-events.v1"]

    growing = label_regex(rules["QueueGrowing"]["expr"], "queue")
    assert matching(growing) == ["ticketing.core-events.v1", "notification.core-events.v1"]

    dead = label_regex(rules["DeadLetteredMessages"]["expr"], "queue")
    assert matching(dead) == ["ticketing.core-events.v1.dlq", "notification.core-events.v1.dlq"]

    expected_for = {
        "BrokerDown": "2m",
        "BrokerResourceAlarm": "1m",
        "QueueGrowing": "10m",
        "ConsumerMissing": "2m",
        "DeadLetteredMessages": "1m",
        "ServiceErrorRate": "5m",
    }
    for name, rule in rules.items():
        runbook = "service-operations" if name == "ServiceErrorRate" else "broker-operations"
        assert rule["for"] == expected_for[name], name
        assert rule["annotations"]["runbook"] == f"docs/{runbook}.md#{name.lower()}", name


def test_nfr_sec_02_alerting_config_has_no_credentials():
    document = compose()
    alertmanager = document["services"]["alertmanager"]
    content = document["configs"]["alertmanager-config"]["content"]

    assert "smtp_auth_password_file: /run/secrets/alert_smtp_password" in content
    assert "smtp_auth_password:" not in content
    assert "ALERT_SMTP_PASSWORD" not in content
    assert "send_resolved: true" in content
    assert "group_by: [alertname, queue]" in content
    assert "repeat_interval: 4h" in content
    assert alertmanager["secrets"] == ["alert_smtp_password"]
    assert document["secrets"]["alert_smtp_password"] == {"environment": "ALERT_SMTP_PASSWORD"}
    # Missing SMTP values stop the emails, never the deploy (Invariant 7): no `:?` here.
    assert ":?" not in content


def test_nfr_obs_05_empty_smtp_user_sends_without_login():
    """TD-004: an empty user means no login, for a relay. The password line must stay in .env,
    because Compose will not start a service whose environment secret names an unset variable."""
    content = compose()["configs"]["alertmanager-config"]["content"]
    assert 'smtp_auth_username: "${ALERT_SMTP_USER:-}"' in content
    assert "smtp_require_tls: ${ALERT_SMTP_REQUIRE_TLS:-true}" in content
    example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "\nALERT_SMTP_PASSWORD=" in example
    assert "keep both lines" in example

    files = [path for path in OBSERVABILITY.rglob("*") if path.is_file()]
    committed = "\n".join(path.read_text(encoding="utf-8") for path in files)
    for secret in ("smtp_auth_password:", "GF_SECURITY_ADMIN_PASSWORD", "replace-with-"):
        assert secret not in committed, secret


TEMPLATES_DIR = "/etc/alertmanager/templates"
EMAIL_TEMPLATE = OBSERVABILITY / "alertmanager" / "email.tmpl"
GRAFANA_URL_TEMPLATE = '{{ template "metro.grafanaURL" . }}'


def test_nfr_obs_05_alert_email_loads_project_template():
    """link-alert-emails-to-grafana TD-002, TD-003: the receiver renders the project's body, and
    Alertmanager loads it together with the rendered Grafana address."""
    document = compose()
    content = document["configs"]["alertmanager-config"]["content"]
    assert f"templates: ['{TEMPLATES_DIR}/*.tmpl']" in content
    assert "html: '{{ template \"email.metro.html\" . }}'" in content
    alertmanager = document["services"]["alertmanager"]
    url_file = {"source": "alertmanager-grafana-url", "target": f"{TEMPLATES_DIR}/grafana-url.tmpl"}
    assert url_file in alertmanager["configs"]
    mount = f"./infra/observability/alertmanager/email.tmpl:{TEMPLATES_DIR}/email.tmpl:ro"
    assert mount in alertmanager["volumes"]


def test_nfr_obs_05_alert_email_links_open_grafana():
    """TD-002: every link goes through the rendered Grafana address; none to Alertmanager or
    Prometheus, whose ports are not published (ADR-014)."""
    template = EMAIL_TEMPLATE.read_text(encoding="utf-8")
    # A link starts with a template call, whose own quotes are part of the href.
    hrefs = re.findall(r'href="((?:\{\{[^}]*\}\})?[^"]*)"', template)
    assert hrefs
    for href in hrefs:
        assert href.startswith(GRAFANA_URL_TEMPLATE), href
    alert_list = f"{GRAFANA_URL_TEMPLATE}/alerting/groups?alertmanager=Alertmanager"
    assert f'href="{alert_list}"' in template
    assert f"{GRAFANA_URL_TEMPLATE}/d/broker" in template
    assert f"{GRAFANA_URL_TEMPLATE}/d/services" in template
    assert '{{ define "email.metro.html" }}' in template
    assert '{{ define "__alertmanagerURL" }}' + alert_list + "{{ end }}" in template
    for internal in ("GeneratorURL", "ExternalURL"):
        assert internal not in template, internal


def test_nfr_obs_05_alert_list_link_names_the_provisioned_data_source():
    """TD-002: Grafana picks the Alertmanager of its alert list by data source name, not uid; an
    unknown name silently shows Grafana's own, empty Alertmanager. Renaming the data source must
    change the link too."""
    provisioning = OBSERVABILITY / "grafana" / "provisioning" / "datasources" / "datasources.yml"
    sources = read_yaml(provisioning)["datasources"]
    name = next(source["name"] for source in sources if source["uid"] == "alertmanager")
    template = EMAIL_TEMPLATE.read_text(encoding="utf-8")
    links = re.findall(r"/alerting/groups\?alertmanager=([^\"{]+)", template)
    assert links == [name, name]


def test_nfr_dep_05_grafana_url_rendered_with_local_default():
    """TD-001: a missing GRAFANA_URL gives local links, never a failed deploy (Invariant 7)."""
    content = compose()["configs"]["alertmanager-grafana-url"]["content"]
    assert content.strip() == (
        '{{ define "metro.grafanaURL" }}${GRAFANA_URL:-http://localhost:3000}{{ end }}'
    )


def test_nfr_obs_01_broker_logs_json_configured():
    conf_path = REPO_ROOT / "infra" / "rabbitmq" / "conf.d" / "20-logging.conf"
    assert "log.console.formatter = json" in conf_path.read_text(encoding="utf-8")
    mount = "./infra/rabbitmq/conf.d/20-logging.conf:/etc/rabbitmq/conf.d/20-logging.conf:ro"
    assert mount in compose()["services"]["rabbitmq"]["volumes"]


def test_nfr_obs_01_alloy_collects_every_compose_service():
    services = compose()["services"]
    alloy = services["alloy"]
    assert "/var/run/docker.sock:/var/run/docker.sock:ro" in alloy["volumes"]
    assert any(volume.startswith("alloy-data:") for volume in alloy["volumes"])

    config = (OBSERVABILITY / "alloy" / "config.alloy").read_text(encoding="utf-8")
    # Every container on the host, no filter, labelled by its Compose service.
    assert 'discovery.docker "containers"' in config
    assert "targets       = discovery.docker.containers.targets" in config
    assert '"__meta_docker_container_label_com_docker_compose_service"' in config
    assert 'target_label  = "service"' in config
    assert "drop" not in config and "keep" not in config
    assert 'url = "http://loki:3100/loki/api/v1/push"' in config

    # Docker's own logs stay, so `docker compose logs` works while Loki is down (TD-005).
    for name in APPLICATION:
        assert "logging" not in services[name], name


def test_nfr_dat_01_logs_retained_seven_days():
    loki = read_yaml(OBSERVABILITY / "loki" / "loki.yml")
    assert loki["limits_config"]["retention_period"] == "168h"
    assert loki["compactor"]["retention_enabled"] is True
    volumes = compose()["services"]["loki"]["volumes"]
    assert any(volume.startswith("loki-data:") for volume in volumes)


def test_nfr_sec_02_grafana_requires_login_and_injected_password():
    grafana = compose()["services"]["grafana"]
    environment = grafana["environment"]
    assert environment["GF_SECURITY_ADMIN_PASSWORD"].startswith("${GRAFANA_ADMIN_PASSWORD:?")
    assert environment["GF_AUTH_ANONYMOUS_ENABLED"] == "false"
    assert environment["GF_USERS_ALLOW_SIGN_UP"] == "false"
    assert grafana["ports"] == ["${GRAFANA_PORT:-3000}:3000"]


def test_nfr_avl_02_observability_stack_isolated_from_the_application():
    services = compose()["services"]
    limits = {
        "prometheus": "512m",
        "alertmanager": "128m",
        "grafana": "256m",
        "loki": "512m",
        "alloy": "256m",
    }
    for name in STACK:
        service = services[name]
        assert service["mem_limit"] == limits[name], name
        assert service["restart"] == "unless-stopped", name
        assert re.fullmatch(r"[\w./-]+:v?\d+\.\d+\.\d+", service["image"]), name
        # Only grafana is published on the host.
        assert ("ports" in service) == (name == "grafana"), name
        # loki's image has no shell; prometheus scrapes it instead (design TD-001).
        assert ("healthcheck" in service) == (name != "loki"), name

    for name, service in services.items():
        if name not in STACK:
            assert not set(service.get("depends_on", {})) & set(STACK), name


def test_nfr_obs_02_dashboard_shows_all_consumer_queues():
    dashboard_path = OBSERVABILITY / "grafana" / "dashboards" / "broker.json"
    dashboard = json.loads(dashboard_path.read_text(encoding="utf-8"))
    assert dashboard["uid"] == "broker"
    panels = dashboard["panels"]
    exprs = [target["expr"] for panel in panels for target in panel.get("targets", [])]

    for family in ("messages_ready", "messages_unacked", "consumers"):
        queries = [expr for expr in exprs if f"rabbitmq_detailed_queue_{family}" in expr]
        assert queries, family
        assert matching(label_regex(queries[0], "queue")) == list(QUEUES), family

    for metric in (
        "rabbitmq_global_messages_received_total",
        "rabbitmq_global_messages_delivered_total",
        "rabbitmq_global_messages_acknowledged_total",
        # Rejections that reached a DLQ; expired counts every normal retry (review.md, task 2.1).
        "rabbitmq_global_messages_dead_lettered_rejected_total",
        "rabbitmq_alarms_memory_used_watermark",
        "rabbitmq_alarms_free_disk_space_watermark",
        'ALERTS{alertstate="firing"}',
        '{service="rabbitmq"}',
    ):
        assert any(metric in expr for expr in exprs), metric

    datasources = read_yaml(
        OBSERVABILITY / "grafana" / "provisioning" / "datasources" / "datasources.yml"
    )
    uids = {source["uid"] for source in datasources["datasources"]}
    used = {panel["datasource"]["uid"] for panel in panels}
    assert uids == {"prometheus", "loki", "alertmanager"}
    assert used <= uids


BACKENDS = ("core", "ticketing", "notification")


def test_nfr_obs_02_prometheus_scrapes_every_backend():
    # add-service-request-metrics TD-003: one job per backend, named after it, on its Compose port.
    jobs = {job["job_name"]: job for job in prometheus_config()["scrape_configs"]}
    services = compose()["services"]
    for name in BACKENDS:
        port = services[name]["environment"]["PORT"]
        assert jobs[name].get("metrics_path", "/metrics") == "/metrics", name
        assert jobs[name]["static_configs"] == [{"targets": [f"{name}:{port}"]}], name
        # The global 15 s interval and the 7-day retention apply, as for the broker.
        assert "scrape_interval" not in jobs[name], name


def test_nfr_obs_02_services_dashboard_shows_rate_errors_latency_and_health():
    # add-service-request-metrics TD-005, checked like the Broker dashboard.
    dashboard_path = OBSERVABILITY / "grafana" / "dashboards" / "services.json"
    dashboard = json.loads(dashboard_path.read_text(encoding="utf-8"))
    assert dashboard["uid"] == "services"
    panels = dashboard["panels"]
    exprs = [target["expr"] for panel in panels for target in panel.get("targets", [])]

    def queries(*fragments: str) -> list[str]:
        return [expr for expr in exprs if all(fragment in expr for fragment in fragments)]

    assert queries("up{")
    assert queries("rate(http_requests_total{", "sum by (job)")
    assert queries("http_requests_total{", 'status=~"4.."')
    assert queries("http_requests_total{", 'status=~"5.."')
    assert queries("histogram_quantile(0.95", "http_request_duration_seconds_bucket", "le")
    # Every query covers exactly the three backends, one series per service.
    for expr in exprs:
        jobs = label_regex(expr, "job")
        assert [name for name in (*BACKENDS, "rabbitmq", "loki") if jobs.fullmatch(name)] == list(
            BACKENDS
        ), expr
        assert "up{" in expr or "by (job" in expr, expr
    assert len(exprs) == 5

    datasources = read_yaml(
        OBSERVABILITY / "grafana" / "provisioning" / "datasources" / "datasources.yml"
    )
    uids = {source["uid"] for source in datasources["datasources"]}
    assert {panel["datasource"]["uid"] for panel in panels} <= uids
