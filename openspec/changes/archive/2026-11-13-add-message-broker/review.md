# Review Evidence

## Task 1.1

- Claim: The event envelope and initial Core trip/disruption schemas accept valid fixtures and reject invalid fixtures.
- Command: `@' ... '@ | python -` using `jsonschema.Draft202012Validator` and `FormatChecker` against `tests/contracts/event_fixtures.json`.
- Exit code: 0
- Verdict: PASS

## AI usage

- Agent: GitHub Copilot.
- Tasks delegated: None.
- Human interventions: The user made the Docker daemon available before the implementation resumed.
- Validation failures: The first validation command failed because of PowerShell/Python quoting; the next command exposed an unresolved `$ref` URL. Initial broker startup also failed while Docker was unavailable.
- Rework: Updated the event schemas to reference the versioned envelope `$id`, replaced the RabbitMQ boot-time import with an automatic post-start importer, and reran validation successfully.

## Task 1.2

- Claim: The RabbitMQ ADR records the approved topology, communication path, alternatives and affected requirements.
- Command: PowerShell content verification checking `docs/adr/001-rabbitmq-event-messaging.md` for the required decision and traceability terms.
- Exit code: 0
- Verdict: PASS

## Task 2.1

- Claim: A clean deployment starts RabbitMQ, imports the topology automatically, and exposes the durable exchange, consumer queues and retry/dead-letter paths.
- Command: `docker compose config --quiet`; `docker compose down --volumes --remove-orphans`; `docker compose up -d rabbitmq rabbitmq-init`; `docker compose wait rabbitmq-init`; PowerShell topology verification with `rabbitmqctl list_exchanges` and `rabbitmqctl list_queues`.
- Exit code: 0 for the final deployment and topology verification.
- Verdict: PASS
- Rework: Replaced boot-time definitions import with a healthy broker plus automatic `rabbitmq-init` importer after RabbitMQ 4 boot; corrected `rabbitmqadmin definitions import --file` syntax.

## Task 2.2

- Claim: Broker defaults, persistent storage, internal networking and readiness are reproducible from the committed configuration.
- Command: `docker compose config --quiet`; `docker compose --env-file .env.example up -d rabbitmq rabbitmq-init`; `docker compose wait rabbitmq-init`; PowerShell inspection of broker health, mounts and networks.
- Exit code: 0
- Verdict: PASS

## Task 2.3

- Claim: Broker operations, connection settings, queue ownership, retries, dead-letter handling, credentials and rollback are documented and match the deployment.
- Command: `docker compose config --quiet`; documented `docker compose ps -a`, logs, health, exchange/queue listing and `docker compose restart rabbitmq` commands.
- Exit code: 0 for all executed commands.
- Verdict: PASS

## Task 3.1

- Claim: Real RabbitMQ integration tests verify delivery to both consumer queues and preservation of the event envelope.
- Command: `docker compose up -d --wait rabbitmq`; `powershell -NoProfile -ExecutionPolicy Bypass -File tests/integration/test_message_broker.ps1`.
- Exit code: 0
- Verdict: PASS
- Validation failures: The first invocation used unavailable `pwsh`; the second was blocked by the machine script execution policy. The process-scoped Windows PowerShell invocation passed.

## Task 3.2

- Claim: Failure tests cover invalid contracts, duplicate and out-of-order delivery, persistent pending events across restart and dead-letter routing.
- Command: `powershell -NoProfile -ExecutionPolicy Bypass -File tests/integration/test_message_broker_failures.ps1`.
- Exit code: 0
- Verdict: PASS
- Rework: Isolated stale queue messages, changed test publishes to persistent delivery mode and moved persistent publishing inside the broker network to avoid Windows JSON argument quoting and management-port exposure.

## Task 3.3

- Claim: A blocked acknowledgement on Ticketing does not prevent Notification from receiving the same event, and Ticketing observes redelivery.
- Command: `docker compose up -d --wait rabbitmq`; `powershell -NoProfile -ExecutionPolicy Bypass -File tests/integration/test_message_broker_isolation.ps1`.
- Exit code: 0
- Verdict: PASS

## Initial Task 2.1 Validation Attempt

- Claim: The RabbitMQ container can start and declare its topology without manual setup.
- Command: `docker compose up -d rabbitmq; docker compose ps`.
- Exit code: non-zero; Docker could not connect to `//./pipe/dockerDesktopLinuxEngine` because the daemon is not running.
- Verdict: FAIL at the time of the attempt; superseded by the later Task 2.1 PASS after the Docker daemon became available.

## Artifact Claims

- Proposal scope and requirement mapping: PASS.
- Event-messaging spec delta and scenarios: PASS.
- RabbitMQ design decisions, alternatives, recovery and rollback: PASS.
- Implementation tasks and traceability references: PASS.

## Final Validation

- Command: `openspec validate add-message-broker --strict`.
- Exit code: 0
- Verdict: PASS

## AI Usage Summary

- Agent: GitHub Copilot.
- Model: GitHub Copilot.
- Tasks delegated: None.
- Human interventions: The user made the Docker daemon available so runtime verification could continue.
- Validation failures and rework are recorded in the task sections above.
