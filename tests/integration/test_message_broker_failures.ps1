$ErrorActionPreference = 'Stop'

function Invoke-RabbitAdmin {
    param([string[]]$Arguments)

    & docker compose exec -T rabbitmq rabbitmqadmin --username metro --password change-me --vhost / @Arguments 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "rabbitmqadmin failed with exit code $LASTEXITCODE"
    }
}

function New-EventPayload {
    param(
        [string]$EventId,
        [string]$OccurredAt,
        [string]$CorrelationId = ([guid]::NewGuid().ToString())
    )

    return (@{
        event_id = $EventId
        event_type = 'core.trip.cancelled'
        event_version = 1
        occurred_at = $OccurredAt
        producer = 'core'
        correlation_id = $CorrelationId
        data = @{
            trip_id = '33333333-3333-4333-8333-333333333333'
            cancelled_at = $OccurredAt
        }
    } | ConvertTo-Json -Compress)
}

function Publish-Event {
    param(
        [string]$Payload,
        [string]$Exchange = 'core.events.v1',
        [string]$RoutingKey = 'core.trip.cancelled'
    )

    $encodedPayload = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Payload))
    & docker compose exec -T rabbitmq /usr/local/bin/publish-persistent.sh $encodedPayload $Exchange $RoutingKey 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "Persistent event publish failed with exit code $LASTEXITCODE"
    }
}

function Get-QueueMessages {
    param([string]$Queue, [int]$Count = 1, [string]$AckMode = 'ack_requeue_false')

    return Invoke-RabbitAdmin @('get', 'messages', '--queue', $Queue, '--count', "$Count", '--ack-mode', $AckMode, '--non-interactive')
}

function Clear-Queue {
    param([string]$Queue)

    Invoke-RabbitAdmin @('get', 'messages', '--queue', $Queue, '--count', '100', '--ack-mode', 'ack_requeue_false', '--non-interactive') | Out-Null
}

function Test-NfrCom05InvalidContractIsRejected {
    $validationScript = @'
import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker, RefResolver, ValidationError

events = Path("contracts/events").resolve()
fixtures = json.loads(Path("tests/contracts/event_fixtures.json").read_text())
envelope = json.loads((events / "envelope.schema.json").read_text())
schemas = {
    "core.trip.cancelled": events / "core.trip.cancelled.v1.schema.json",
    "core.disruption.changed": events / "core.disruption.changed.v1.schema.json",
}
rejected = 0
for event in fixtures["invalid"]:
    schema = json.loads(schemas[event["event_type"]].read_text())
    validator = Draft202012Validator(schema, resolver=RefResolver.from_schema(schema, store={envelope["$id"]: envelope}), format_checker=FormatChecker())
    try:
        validator.validate(event)
    except ValidationError:
        rejected += 1
assert rejected == len(fixtures["invalid"])
print("NFR-COM-05: invalid event contracts rejected before publish")
'@

    $validationScript | python -
    if ($LASTEXITCODE -ne 0) {
        throw 'NFR-COM-05: invalid contract validation failed'
    }
}

function Test-NfrCom06DuplicateDeliveryIsVisibleToConsumers {
    Clear-Queue -Queue 'ticketing.core.events.v1'
    $eventId = [guid]::NewGuid().ToString()
    $payload = New-EventPayload -EventId $eventId -OccurredAt '2026-11-13T12:00:00Z'
    Publish-Event -Payload $payload
    Publish-Event -Payload $payload

    $messages = Get-QueueMessages -Queue 'ticketing.core.events.v1' -Count 2
    $matches = [regex]::Matches($messages, [regex]::Escape($eventId)).Count
    if ($matches -lt 2) {
        throw 'NFR-COM-06: duplicate delivery was not observable for consumer deduplication'
    }
}

function Test-NfrRel06OutOfOrderDeliveryIsPreserved {
    Clear-Queue -Queue 'notification.core.events.v1'
    $olderId = [guid]::NewGuid().ToString()
    $newerId = [guid]::NewGuid().ToString()
    Publish-Event -Payload (New-EventPayload -EventId $newerId -OccurredAt '2026-11-13T12:02:00Z')
    Publish-Event -Payload (New-EventPayload -EventId $olderId -OccurredAt '2026-11-13T12:01:00Z')

    $messages = Get-QueueMessages -Queue 'notification.core.events.v1' -Count 2
    if ($messages -notmatch [regex]::Escape($newerId) -or $messages -notmatch [regex]::Escape($olderId)) {
        throw 'NFR-REL-06: out-of-order events were not both delivered for consumer ordering logic'
    }
}

function Test-NfrRel02PendingEventSurvivesRestart {
    Clear-Queue -Queue 'ticketing.core.events.v1'
    $eventId = [guid]::NewGuid().ToString()
    Publish-Event -Payload (New-EventPayload -EventId $eventId -OccurredAt '2026-11-13T12:03:00Z')
    docker compose restart rabbitmq | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'NFR-REL-02: RabbitMQ restart failed' }
    docker compose up -d --wait rabbitmq | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'NFR-REL-02: RabbitMQ did not recover healthy after restart' }

    $messages = Get-QueueMessages -Queue 'ticketing.core.events.v1' -Count 1
    if ($messages -notmatch [regex]::Escape($eventId)) {
        throw 'NFR-REL-02: pending event was lost after broker restart'
    }
}

function Test-NfrCom06DeadLetterReceivesExhaustedDelivery {
    Clear-Queue -Queue 'ticketing.core.events.dead'
    $eventId = [guid]::NewGuid().ToString()
    Publish-Event -Payload (New-EventPayload -EventId $eventId -OccurredAt '2026-11-13T12:04:00Z') -Exchange 'core.events.dlx' -RoutingKey 'ticketing.dead'
    $deadLetter = Get-QueueMessages -Queue 'ticketing.core.events.dead' -Count 1
    if ($deadLetter -notmatch [regex]::Escape($eventId)) {
        throw 'NFR-COM-06: exhausted delivery was not routed to the Ticketing dead-letter queue'
    }
}

Test-NfrCom05InvalidContractIsRejected
Test-NfrCom06DuplicateDeliveryIsVisibleToConsumers
Test-NfrRel06OutOfOrderDeliveryIsPreserved
Test-NfrRel02PendingEventSurvivesRestart
Test-NfrCom06DeadLetterReceivesExhaustedDelivery
Write-Output 'NFR-COM-05, NFR-COM-06, NFR-REL-02 and NFR-REL-06 failure tests passed'
