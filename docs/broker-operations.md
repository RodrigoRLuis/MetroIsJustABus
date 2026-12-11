# Broker operations runbook

How to watch the message broker, what each alert means, and how to inspect, recover and replay dead-lettered events.
The backends' own traffic, errors and latency are in [service-operations.md](service-operations.md).
The stack is described in [ADR-014](adr/014-observability-stack.md). The topology and the delivery guarantees are
in [broker-topology.md](broker-topology.md).

All commands run on the VM from `/opt/metroisjustabus` (or from the repository root locally, with your own env
file and `-p` project). In production:

```sh
cd /opt/metroisjustabus
alias dc='docker compose --env-file .env'
```

## Dashboard

Open `http://<vm-address>:3000` (`GRAFANA_PORT`) and log in as `admin` with `GRAFANA_ADMIN_PASSWORD` from the
VM's `.env`. That variable is required: without it every `docker compose` command fails, including a deploy
and its rollback, because Grafana gets no default admin password. If port 3000 is not reachable from your
network, tunnel it and open `http://localhost:3000`:

```sh
ssh -L 3000:localhost:3000 <user>@dei-prod-vm
```

The **MetroIsJustABus / Broker** dashboard (`/d/broker`) shows:

| Panel | What to look for |
|---|---|
| Queues: ready, unacked and consumers | A primary queue (`*.core-events.v1`) with 0 consumers has no worker attached. Anything in a `.dlq` needs a decision (below). Retry queues empty themselves within 8 s. |
| Broker up / Resource alarms | `DOWN` or `ALARM` means publishing has stopped. |
| Firing alerts | The same alerts that are emailed. |
| Ready messages / Consumers per queue | Trends: a primary queue that only grows is not being consumed. |
| Publish, delivery, acknowledgement and dead-lettering rates | Dead-lettered counts only rejections that reached a DLQ. Normal retries are not counted. |
| Broker logs | The broker's JSON logs from Loki. Search any service with Explore: `{service="core"} \| json \| correlation_id="<id>"`. |

## Alerts

Alerts are emailed to `ALERT_EMAIL_TO` and resolve on their own when the condition clears. The definitions and
their tests are in `infra/observability/prometheus/alerts.yml` and `alerts.test.yml`.

### BrokerDown

The broker's metrics could not be collected for 2 minutes, so the broker is down or unreachable. Core keeps
accepting changes into its outbox, and the consumers wait. Nothing is lost.

```sh
dc ps rabbitmq
dc logs --tail 100 rabbitmq
dc up -d rabbitmq            # if it is stopped; restart: unless-stopped normally does this
```

After it is healthy, `core-worker` and `notification-worker` reconnect on their own (they exit and are
restarted). Check that both are `healthy` with `dc ps`. The alert resolves when the broker is scraped again.

### BrokerResourceAlarm

The broker raised its memory or disk alarm (`alarm` label), so it blocks every publisher. Core's dispatcher fails
its publishes, retries and restarts, and the events wait in the outbox.

```sh
dc exec rabbitmq rabbitmq-diagnostics -q alarms
dc exec rabbitmq rabbitmqctl list_queues -p / name messages
df -h /
```

- **Disk:** free space on the VM (`docker image prune`, old logs). The alarm clears by itself.
- **Memory:** usually one queue holding too many messages. Until ticketing consumes its queue (#38), the likely
  cause is `ticketing.core-events.v1` (see QueueGrowing). Drain it as described there.

### QueueGrowing

A primary queue has held more than 1000 ready messages for 10 minutes. Either its consumer is down (see
ConsumerMissing) or it is slower than the events arrive.

**Expected for `ticketing.core-events.v1` until #38:** ticketing does not consume its queue yet, so every trip
event accumulates there. The team decided to leave it uncapped and keep this alert on. If the queue ever puts the
broker at risk (BrokerResourceAlarm), purge it. Ticketing rebuilds its trip copy by backfill from core and does
not read this queue yet:

```sh
dc exec rabbitmq rabbitmqctl purge_queue -p / ticketing.core-events.v1
```

To silence the alert for a while instead, see [Silencing an alert](#silencing-an-alert).

### ConsumerMissing

The primary queue of a deployed consumer (`notification.core-events.v1`) has had no consumer for 2 minutes, so
notification is not receiving core's changes. The events wait in the queue.

```sh
dc ps notification-worker
dc logs --tail 100 notification-worker
```

The worker exits when its database or the broker stays unreachable after its retries, and the restart policy
starts it again. A worker that keeps exiting names the cause in its last `ERROR` line. Fix that cause (usually
`notification-db`), then `dc up -d notification-worker`.

### DeadLetteredMessages

A consumer's dead-letter queue holds at least one event. The consumer either rejected it as malformed or failed on
it after its last retry. Every such event needs a decision: replay or purge. Start by inspecting it (next section)
and reading the consumer's log around that time for the `event_id`.

## Dead-lettered events

### Inspect

The tool runs as its own Compose service, `dlq-replay`, connected as the `dlq-replay` broker user, which may only
read the two dead-letter queues and publish to the default exchange (ADR-016). It is in the `tools` profile, so
`up` never starts it. List the events without changing the queue (one JSON line each, with no event data):

```sh
dc run --rm dlq-replay --consumer notification
```

```json
{"event_id":"…","event_type":"core.trip.cancelled","correlation_id":"…","retry_count":4,"dead_letter_reason":"rejected"}
```

`retry_count` 4 means it failed after all retries. 0 (or no retries) usually means the event was malformed. Find
the cause in the consumer's log, or in Grafana Explore with `{service="notification-worker"} |= "<event_id>"`.

### Recover and replay

Fix the cause first: a bug fix deployed, a missing binding, a database back. Otherwise the event fails again.
Then replay everything, or one event:

```sh
dc run --rm dlq-replay --consumer notification --replay
dc run --rm dlq-replay --consumer notification --replay --event-id <event_id>
```

What the replay guarantees:

- The event goes only to its own consumer's primary queue, never through `core.events.v1`, so the other consumer
  does not receive it again.
- It loses `retry_count` and the dead-letter history, so it gets its 4 retries with backoff again. Moved by hand
  (shovel, the management UI's "move messages"), it would keep `retry_count: 4` and go straight back to the DLQ
  on its next failure.
- A DLQ message is removed only after the broker confirms its replay. If the tool exits 1, it names the
  `event_id`, and that event is still in the DLQ, so run it again.
- Replaying an event twice, or one the consumer already applied, is harmless: consumers deduplicate on
  `event_id` and ignore changes older than the ones they hold.

The tool exits 2 for an unknown consumer. `ticketing` works too, once ticketing consumes its queue.

### Purge

Only after the events have been reviewed and are not worth replaying (for example, malformed test events). This
deletes them permanently:

```sh
dc exec rabbitmq rabbitmqctl purge_queue -p / notification.core-events.v1.dlq
```

## Broker credentials

Each client connects as its own broker user ([broker-topology.md](broker-topology.md#users-and-permissions)).
The passwords are in the VM's `.env`: `RABBITMQ_PASSWORD` (the administrator) and `RABBITMQ_CORE_PASSWORD`,
`RABBITMQ_TICKETING_PASSWORD`, `RABBITMQ_NOTIFICATION_PASSWORD` and `RABBITMQ_DLQ_REPLAY_PASSWORD`. Without one of
the client passwords every `docker compose` command fails and names it, and a deploy rolls back to the last healthy
commit.

Check who has which rights, and who is connected as whom (no client should be connected as the administrator):

```sh
dc exec rabbitmq rabbitmqctl -q list_permissions -p /
dc exec rabbitmq rabbitmqctl -q list_connections user
```

**Rotate a client password:** set a new value in `.env` (`openssl rand -hex 16`: at least 16 characters, letters,
digits, `.`, `_`, `~` or `-` only), then `dc up -d`. The definitions step sets the new password, and Compose
recreates the client because its URL changed. Until the client restarts it keeps its open connection; a client
that reconnects with the old password is refused and retries until it has the new one.

**Change the administrator password:** RabbitMQ sets it only when its volume is first created. Change it in the
broker, then in `.env`:

```sh
dc exec rabbitmq rabbitmqctl change_password metro '<new password>'
```

**Remove a user that is no longer configured:** the definitions step adds and updates users but never deletes one.

```sh
dc exec rabbitmq rabbitmqctl delete_user <user>
```

**The broker's node name:** RabbitMQ keeps its queues, users and permissions under `rabbit@<hostname>`, and the
Compose file fixes the hostname to `RABBITMQ_HOSTNAME` (default `rabbitmq`). Never change it on a running
environment: the broker would start empty while its data stays unread in the volume, and every healthcheck would
still pass. An environment whose broker ran before the name was fixed keeps its old one; read it before the first
deploy with the setting, and put it in `.env`:

```sh
docker inspect -f '{{.Config.Hostname}}' "$(dc ps -q rabbitmq)"
```

If queued events seem to have vanished after a deploy, compare `dc exec rabbitmq hostname` with the
`rabbit@...` directories in `dc exec rabbitmq ls /var/lib/rabbitmq/mnesia`; setting `RABBITMQ_HOSTNAME` back to
the old name and running `dc up -d` makes the broker read that data again. A production deploy fails while
`RABBITMQ_HOSTNAME` is missing from `.env`, and its automatic rollback keeps the name even on a commit that predates
it. For a manual rollback to such a commit, add the same override:

```sh
printf 'services:\n  rabbitmq:\n    hostname: ${RABBITMQ_HOSTNAME}\n' > /tmp/broker-hostname.yml
docker compose --env-file .env -f docker-compose.yml -f /tmp/broker-hostname.yml up -d --remove-orphans
```

**The broker is unreachable from my laptop:** expected. It is on an internal network and publishes no port. Use
`dc exec rabbitmq ...` on the VM, or the dashboard.

## Silencing an alert

During planned work, silence an alert instead of ignoring its emails:

```sh
dc exec alertmanager amtool silence add alertname=QueueGrowing queue=ticketing.core-events.v1 \
  --duration=24h --author="<your name>" --comment="ticketing consumer not deployed yet (#38)" \
  --alertmanager.url=http://localhost:9093
dc exec alertmanager amtool silence query --alertmanager.url=http://localhost:9093
dc exec alertmanager amtool silence expire <silence-id> --alertmanager.url=http://localhost:9093
```

## Testing alert delivery

Send a test alert and check that the email arrives:

```sh
dc exec alertmanager amtool alert add DeliveryTest severity=warning \
  --annotation='summary="Test of alert email delivery"' --alertmanager.url=http://localhost:9093
dc logs --tail 20 alertmanager    # the SMTP error, if any; a sent email logs nothing at the default level
```

The email's links open Grafana, signed in: the button "Open the alert list in Grafana" shows the alerts of the
`Alertmanager` data source (the test alert among them), and each alert links to its dashboard (Services for
`ServiceErrorRate`, Broker for the others). They use `GRAFANA_URL`, Grafana's address as the team reaches it over
the VPN, in the VM's `.env`; without it they point at `http://localhost:3000`. If a link opens a page with no
alerts or the wrong host, check `GRAFANA_URL`.

The SMTP values are `ALERT_SMTP_HOST` (host:port), `ALERT_SMTP_USER`, `ALERT_SMTP_PASSWORD`, `ALERT_EMAIL_FROM`
and `ALERT_EMAIL_TO` in the VM's `.env`. For a relay without login, set `ALERT_SMTP_USER=` and
`ALERT_SMTP_PASSWORD=` empty, but keep both lines: without an `ALERT_SMTP_PASSWORD` line, Compose does not
start Alertmanager and the deploy fails. After changing them or `GRAFANA_URL`, the next deploy recreates
Alertmanager; to apply them at once, run `dc up -d --no-deps --force-recreate alertmanager`: a plain `up -d` does
not notice a change in the rendered configuration. Silences and the notification log survive the recreate.

### Production: DEI's relay

Since 2026-12-11, production sends through DEI's mail server without a login. The DEI helpdesk confirmed that
hosts on DEI's internal network may relay through it, so no account's password is stored on the VM. The VM's `.env`
has:

```sh
ALERT_SMTP_HOST=smtp.dei.uc.pt:587
ALERT_SMTP_USER=
ALERT_SMTP_PASSWORD=
ALERT_SMTP_REQUIRE_TLS=false
ALERT_EMAIL_FROM='MetroIsJustABus alerts <a-real-mailbox@dei.uc.pt>'
```

- **Why no TLS:** the server's STARTTLS offers only DHE and RSA key exchange. Go's TLS library, which
  Alertmanager uses, supports neither: it never had DHE, and Go 1.27 removed RSA key exchange along with the
  `GODEBUG=tlsrsakex=1` switch, which now stops Alertmanager from starting. With TLS required, every send fails
  with `send STARTTLS command: remote error: tls: handshake failure`. Without TLS, alerts cross DEI's internal
  network in the clear. They carry alert names, queue names and summaries, and no credentials, because there is
  no login. If DEI enables ECDHE ciphers, set `ALERT_SMTP_REQUIRE_TLS=true` again.
- **Sender:** `ALERT_EMAIL_FROM` must be a real DEI mailbox, such as a team member's student address. DEI refuses
  any other sender (`553 5.3.0 ... User unknown`). A `gmail.com` sender relayed through DEI would also fail Gmail's
  sender checks and land in spam or be refused. The name before the address is what inboxes show, so the alerts
  read as "MetroIsJustABus alerts". Keep the single quotes in `.env`, because the value contains spaces.
- **Checking the relay from the VM**, outside Alertmanager:

  ```sh
  docker run --rm -i python:3.12-alpine python - <<'EOF'
  import smtplib
  s = smtplib.SMTP("smtp.dei.uc.pt", 587, timeout=15); s.ehlo()
  s.starttls(); print(s.sock.version(), s.sock.cipher()[0]); s.quit()
  EOF
  ```

  A cipher name starting with `ECDHE-` means the server now supports a key exchange Go can use, so TLS can be
  required again.

## After a broker or VM restart

Nothing is needed by hand. Every service has `restart: unless-stopped`, and queues, messages and the topology are
durable. Within a couple of minutes:

1. `dc ps`: `rabbitmq`, `core-worker` and `notification-worker` are `healthy`.
2. Dashboard: `notification.core-events.v1` has 1 consumer again, and the outbox backlog drains (publish rate
   rises, then falls).
3. Any BrokerDown or ConsumerMissing alert sends its resolution email.

On a brand-new broker volume, the broker creates its Erlang cookie on its first boot. Its healthcheck runs only once
that cookie exists, because the check's tools run as root and would otherwise create a cookie the broker cannot read
(`.erlang.cookie: eacces`), which then stays in the volume and keeps the broker from starting.

## After a rollback

A rollback to a commit from before the observability stack leaves its containers running, which is harmless. To
remove them:

```sh
dc up -d --remove-orphans
```
