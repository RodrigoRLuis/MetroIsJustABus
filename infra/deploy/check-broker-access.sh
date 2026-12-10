#!/bin/bash
# Checks, on a deployed stack, that the broker is reachable only as designed (secure-broker-access TD-008,
# ADR-016). The arguments are the Compose command of that stack, for example:
#   bash infra/deploy/check-broker-access.sh docker compose --env-file .env.example
# Exits non-zero, naming each failed check, if the broker answers where it must not or grants a right it must
# not. It prints no credential: the in-container check reads the worker's own RABBITMQ_URL.
set -uo pipefail

[ "$#" -gt 0 ] || { echo "usage: $0 <compose command...>" >&2; exit 2; }
compose=("$@")
failed=0
pass() { echo "PASS: $1"; }
fail() { echo "FAIL: $1" >&2; failed=1; }

# 1. Nothing on the host answers on the broker's AMQP, management or metrics port.
for port in 5672 15672 15692; do
  if timeout 3 bash -c "exec 3<>/dev/tcp/127.0.0.1/$port" 2> /dev/null; then
    fail "the broker port $port is reachable from the host"
  else
    pass "port $port is closed on the host"
  fi
done

# 1b. Nor on the broker's own container address: the host has no address on the broker network.
broker_container=$("${compose[@]}" ps -q rabbitmq 2> /dev/null || true)
addresses=""
if [ -n "$broker_container" ]; then
  addresses=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' \
    "$broker_container" 2> /dev/null || true)
fi
if [ -z "${addresses// /}" ]; then
  fail "the broker's container address could not be read, so its isolation from the host is unchecked"
else
  for address in $addresses; do
    for port in 5672 15672 15692; do
      if timeout 3 bash -c "exec 3<>/dev/tcp/$address/$port" 2> /dev/null; then
        fail "the broker port $port is reachable from the host at its container address $address"
      else
        pass "port $port is closed from the host at the broker's container address $address"
      fi
    done
  done
fi

# 2. A container outside the broker network cannot even resolve the broker's name.
# Only exit status 3, a failed name lookup, passes: any other failure (container stopped, exec or Python
# failing) means the check did not run.
for service in core notification; do
  status=0
  "${compose[@]}" exec -T "$service" python -c "
import socket, sys
try:
    socket.getaddrinfo('rabbitmq', 5672)
except socket.gaierror:
    sys.exit(3)
" > /dev/null 2>&1 || status=$?
  case "$status" in
    3) pass "$service cannot resolve the broker" ;;
    0) fail "$service, outside the broker network, resolves the broker" ;;
    *) fail "$service: the name lookup did not run (exit status $status)" ;;
  esac
done

# 3. Inside core-worker, its own user is refused outside its permissions and by the management API.
if "${compose[@]}" exec -T core-worker python - <<'PYTHON'
import base64
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import unquote, urlsplit

import pika
from pika.exceptions import ChannelClosedByBroker

url = os.environ["RABBITMQ_URL"]
ok = True
connection = pika.BlockingConnection(pika.URLParameters(url))
try:
    connection.channel().basic_get(queue="notification.core-events.v1", auto_ack=False)
    print("core may read notification's queue", file=sys.stderr)
    ok = False
except ChannelClosedByBroker as error:
    if error.reply_code != 403:
        print(f"unexpected refusal {error.reply_code}", file=sys.stderr)
        ok = False
finally:
    if connection.is_open:
        connection.close()

broker = urlsplit(url)
request = urllib.request.Request(f"http://{broker.hostname}:15672/api/overview")
credentials = f"{unquote(broker.username)}:{unquote(broker.password)}"
request.add_header("Authorization", "Basic " + base64.b64encode(credentials.encode()).decode())
try:
    urllib.request.urlopen(request, timeout=5)
    print("core may use the management API", file=sys.stderr)
    ok = False
except urllib.error.HTTPError as error:
    if error.code != 401:
        print(f"unexpected management status {error.code}", file=sys.stderr)
        ok = False
sys.exit(0 if ok else 1)
PYTHON
then
  pass "core's broker user is refused outside its permissions and by the management API"
else
  fail "core's broker user was granted a right it must not have, or could not connect (see above)"
fi

# 4. Prometheus, on both networks, still scrapes the broker (scraped every 15 s).
query='http://localhost:9090/api/v1/query?query=up%7Bjob%3D%22rabbitmq%22%7D'
scraped=false
for _ in $(seq 10); do
  if "${compose[@]}" exec -T prometheus wget -qO- "$query" 2> /dev/null | grep -q '"value":\[[^]]*,"1"\]'; then
    scraped=true
    break
  fi
  sleep 3
done
if [ "$scraped" = true ]; then
  pass "Prometheus scrapes the broker"
else
  fail "Prometheus does not scrape the broker"
fi

exit "$failed"
