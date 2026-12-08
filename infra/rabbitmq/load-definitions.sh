#!/bin/sh
# Loads infra/rabbitmq/definitions.json through the RabbitMQ Management API (TD-001).
# Importing the definitions at broker boot makes RabbitMQ skip creating its default user, so the broker starts
# with the user from the environment and the topology is applied here afterwards. The import is additive and
# idempotent, so running it on every deployment is safe.
set -eu

: "${RABBITMQ_DEFAULT_USER:?set RABBITMQ_DEFAULT_USER}"
: "${RABBITMQ_DEFAULT_PASS:?set RABBITMQ_DEFAULT_PASS}"
: "${RABBITMQ_MANAGEMENT_URL:?set RABBITMQ_MANAGEMENT_URL}"
definitions="${RABBITMQ_DEFINITIONS_FILE:-/etc/rabbitmq/definitions.json}"
attempts="${RABBITMQ_DEFINITIONS_ATTEMPTS:-30}"

# A header instead of user:password in the URL, so the password needs no URL escaping and is not logged.
auth=$(printf '%s:%s' "$RABBITMQ_DEFAULT_USER" "$RABBITMQ_DEFAULT_PASS" | base64 | tr -d '\n')

# The RabbitMQ image has only BusyBox wget; developer hosts (make test-integration) often have only curl.
post_definitions() {
  if command -v curl > /dev/null 2>&1; then
    curl --fail --silent --show-error --output /dev/null \
      --header "Authorization: Basic $auth" \
      --header "Content-Type: application/json" \
      --data-binary "@$definitions" \
      "$RABBITMQ_MANAGEMENT_URL/definitions"
  else
    wget -q -O /dev/null \
      --header "Authorization: Basic $auth" \
      --header "Content-Type: application/json" \
      --post-file "$definitions" \
      "$RABBITMQ_MANAGEMENT_URL/definitions"
  fi
}

# The Management listener can open a moment after the node reports it is running: retry a bounded number of times.
attempt=1
until post_definitions; do
  if [ "$attempt" -ge "$attempts" ]; then
    echo "RabbitMQ definitions were not loaded after $attempt attempts" >&2
    exit 1
  fi
  attempt=$((attempt + 1))
  sleep 2
done
echo "RabbitMQ definitions loaded from $definitions"
