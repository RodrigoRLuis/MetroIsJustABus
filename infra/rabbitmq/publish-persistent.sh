#!/bin/sh
set -eu

payload_base64="$1"
exchange="${2:-core.events.v1}"
routing_key="${3:-core.trip.cancelled}"
payload_file="/tmp/rabbitmq-event.json"
printf '%s' "$payload_base64" | base64 -d > "$payload_file"
rabbitmqadmin \
  --username "${RABBITMQ_DEFAULT_USER}" \
  --password "${RABBITMQ_DEFAULT_PASS}" \
  --vhost "${RABBITMQ_DEFAULT_VHOST}" \
  publish message \
  --exchange "$exchange" \
  --routing-key "$routing_key" \
  --payload-file "$payload_file" \
  --properties '{"delivery_mode":2}' \
  --non-interactive
