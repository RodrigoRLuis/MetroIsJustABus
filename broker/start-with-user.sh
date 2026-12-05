#!/bin/sh
set -eu

rabbitmq-server &
server_pid=$!

forward_shutdown() {
  kill -TERM "$server_pid" 2>/dev/null || true
}
trap forward_shutdown INT TERM

attempt=0
until rabbitmq-diagnostics -q check_running >/dev/null 2>&1; do
  if ! kill -0 "$server_pid" 2>/dev/null; then
    wait "$server_pid"
    exit 1
  fi
  if [ "$attempt" -ge 60 ]; then
    echo "RabbitMQ did not become ready within 60 seconds" >&2
    forward_shutdown
    wait "$server_pid" || true
    exit 1
  fi
  attempt=$((attempt + 1))
  sleep 1
done

if rabbitmqctl list_users --no-table-headers | cut -f1 | grep -Fxq "$RABBITMQ_DEFAULT_USER"; then
  rabbitmqctl change_password "$RABBITMQ_DEFAULT_USER" "$RABBITMQ_DEFAULT_PASS"
else
  rabbitmqctl add_user "$RABBITMQ_DEFAULT_USER" "$RABBITMQ_DEFAULT_PASS"
fi
rabbitmqctl set_permissions -p / "$RABBITMQ_DEFAULT_USER" ".*" ".*" ".*"

wait "$server_pid"
