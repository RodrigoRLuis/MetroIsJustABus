#!/bin/sh
# Checks container state for deployment validation (add-broker-observability TD-007, NFR-OBS-04, NFR-DEP-06).
#
# Usage:
#   docker compose ps -a --format '{{.Service}}|{{.State}}|{{.Health}}|{{.ExitCode}}' \
#     | sh check-containers.sh [--report] --defined "<services the compose file defines>" SERVICE...
#
# A long-running SERVICE passes when it is running and healthy, or running with no healthcheck (empty health).
# A one-off SERVICE (rabbitmq-definitions) passes when it exited with status 0. A SERVICE the compose file does
# not define is skipped, so a rollback to a commit from before that service still probes correctly.
#
# Without --report, any failing service fails the check (exit 1), and each one is named on stderr. With --report,
# each failing service is printed as a GitHub warning and the check still passes: the observability services
# never gate a deploy (Invariant 7).
set -eu

ONE_OFF="rabbitmq-definitions"
report=false
defined=""

while [ $# -gt 0 ]; do
  case "$1" in
    --report) report=true; shift ;;
    --defined) defined="$2"; shift 2 ;;
    *) break ;;
  esac
done

states=$(cat)
failed=0

for service in "$@"; do
  case " $defined " in
    *" $service "*) ;;
    *) echo "skip: $service (not defined by this commit)"; continue ;;
  esac

  line=$(printf '%s\n' "$states" | awk -F'|' -v s="$service" '$1 == s { print; exit }')
  state=$(printf '%s' "$line" | cut -d'|' -f2)
  health=$(printf '%s' "$line" | cut -d'|' -f3)
  code=$(printf '%s' "$line" | cut -d'|' -f4)

  ok=false
  case " $ONE_OFF " in
    *" $service "*) [ "$state" = "exited" ] && [ "$code" = "0" ] && ok=true ;;
    *) [ "$state" = "running" ] && { [ "$health" = "healthy" ] || [ -z "$health" ]; } && ok=true ;;
  esac

  if [ "$ok" = true ]; then
    echo "ok: $service"
  elif [ -z "$line" ]; then
    detail="no container"
  else
    detail="state=$state health=${health:-none} exit=$code"
  fi

  if [ "$ok" = false ]; then
    if [ "$report" = true ]; then
      echo "::warning::Observability service $service is not healthy ($detail)."
    else
      echo "unhealthy: $service ($detail)" >&2
      failed=1
    fi
  fi
done

exit "$failed"
