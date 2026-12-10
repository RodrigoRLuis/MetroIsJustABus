#!/bin/sh
# Loads infra/rabbitmq/definitions.json through the RabbitMQ Management API (TD-001).
# Importing the definitions at broker boot makes RabbitMQ skip creating its default user, so the broker starts
# with the user from the environment and the topology is applied here afterwards. The import is additive and
# idempotent, so running it on every deployment is safe.
#
# It also provisions one broker user per client (secure-broker-access TD-002, ADR-016). The committed definitions
# hold each user's permissions; the passwords come only from the environment and are added to the posted document
# here, never written to the repository. RabbitMQ imports users before permissions and sets each password again on
# every import, so changing a password and redeploying rotates it.
set -eu

: "${RABBITMQ_DEFAULT_USER:?set RABBITMQ_DEFAULT_USER}"
: "${RABBITMQ_DEFAULT_PASS:?set RABBITMQ_DEFAULT_PASS}"
: "${RABBITMQ_MANAGEMENT_URL:?set RABBITMQ_MANAGEMENT_URL}"
definitions="${RABBITMQ_DEFINITIONS_FILE:-/etc/rabbitmq/definitions.json}"
attempts="${RABBITMQ_DEFINITIONS_ATTEMPTS:-30}"

# Broker user and the variable holding its password. Keep in step with "permissions" in definitions.json.
clients="core:RABBITMQ_CORE_PASSWORD ticketing:RABBITMQ_TICKETING_PASSWORD notification:RABBITMQ_NOTIFICATION_PASSWORD dlq-replay:RABBITMQ_DLQ_REPLAY_PASSWORD"

# Every check runs before any request, and reports the variable's name only: never its value.
invalid=0
reject() {
  echo "$1 $2" >&2
  invalid=1
}
case "$RABBITMQ_DEFAULT_PASS" in
  replace-with-*) reject "RABBITMQ_DEFAULT_PASS (RABBITMQ_PASSWORD in the env file)" "is still the placeholder of .env.example; set a real value" ;;
esac
for client in $clients; do
  variable="${client#*:}"
  eval "value=\${$variable:-}"
  # Client passwords go into each service's amqp:// URL unescaped (TD-003) and into JSON here, so only
  # characters that need no escaping in either are allowed.
  if [ -z "$value" ]; then
    reject "$variable" "is not set"
  else
    case "$value" in
      replace-with-*) reject "$variable" "is still the placeholder of .env.example; set a real value" ;;
      *[!A-Za-z0-9._~-]*) reject "$variable" "may hold only letters, digits, '.', '_', '~' and '-'" ;;
      *) [ "${#value}" -ge 16 ] || reject "$variable" "must be at least 16 characters long" ;;
    esac
  fi
done
[ "$invalid" -eq 0 ] || exit 1

# The document with passwords lives only in this one-off container's temporary directory, readable by its owner.
umask 077
document=$(mktemp)
trap 'rm -f "$document"' EXIT
users=""
for client in $clients; do
  eval "value=\${${client#*:}}"
  users="$users${users:+,}{\"name\":\"${client%%:*}\",\"password\":\"$value\",\"tags\":\"\"}"
done
# definitions.json is one JSON object: open it with the users array and keep the rest of the file as it is.
{
  printf '{"users":[%s],' "$users"
  sed '1s/^[[:space:]]*{//' "$definitions"
} > "$document"

# A header instead of user:password in the URL, so the password needs no URL escaping and is not logged.
auth=$(printf '%s:%s' "$RABBITMQ_DEFAULT_USER" "$RABBITMQ_DEFAULT_PASS" | base64 | tr -d '\n')

# The RabbitMQ image has only BusyBox wget; developer hosts (make test-integration) often have only curl.
post_definitions() {
  if command -v curl > /dev/null 2>&1; then
    curl --fail --silent --show-error --output /dev/null \
      --header "Authorization: Basic $auth" \
      --header "Content-Type: application/json" \
      --data-binary "@$document" \
      "$RABBITMQ_MANAGEMENT_URL/definitions"
  else
    wget -q -O /dev/null \
      --header "Authorization: Basic $auth" \
      --header "Content-Type: application/json" \
      --post-file "$document" \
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
echo "RabbitMQ definitions and broker users loaded from $definitions"
