$ErrorActionPreference = 'Stop'

function Invoke-RabbitAdmin {
    param([string[]]$Arguments)

    & docker compose exec -T rabbitmq rabbitmqadmin --username metro --password change-me --vhost / @Arguments 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "rabbitmqadmin failed with exit code $LASTEXITCODE"
    }
}

function Publish-RabbitEvent {
    param([string]$Payload)

    $encodedPayload = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Payload))
    & docker compose exec -T rabbitmq /usr/local/bin/publish-persistent.sh $encodedPayload 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "Persistent event publish failed with exit code $LASTEXITCODE"
    }
}

function Test-NfrCom02EventReachesBothConsumers {
    $eventId = [guid]::NewGuid().ToString()
    $correlationId = [guid]::NewGuid().ToString()
    $payload = (@{
        event_id = $eventId
        event_type = 'core.trip.cancelled'
        event_version = 1
        occurred_at = '2026-11-13T10:00:00Z'
        producer = 'core'
        correlation_id = $correlationId
        data = @{
            trip_id = '33333333-3333-4333-8333-333333333333'
            cancelled_at = '2026-11-13T10:01:00Z'
        }
    } | ConvertTo-Json -Compress)

    Publish-RabbitEvent -Payload $payload

    $ticketingMessage = Invoke-RabbitAdmin @('get', 'messages', '--queue', 'ticketing.core.events.v1', '--count', '1', '--ack-mode', 'ack_requeue_false', '--non-interactive')
    $notificationMessage = Invoke-RabbitAdmin @('get', 'messages', '--queue', 'notification.core.events.v1', '--count', '1', '--ack-mode', 'ack_requeue_false', '--non-interactive')

    if ($ticketingMessage -notmatch [regex]::Escape($eventId)) {
        throw 'NFR-COM-02: Ticketing did not receive the published event'
    }
    if ($notificationMessage -notmatch [regex]::Escape($eventId)) {
        throw 'NFR-COM-02: Notification did not receive the published event'
    }
}

function Test-NfrCom03EventContractIsPreserved {
    $eventId = [guid]::NewGuid().ToString()
    $payload = (@{
        event_id = $eventId
        event_type = 'core.trip.cancelled'
        event_version = 1
        occurred_at = '2026-11-13T10:00:00Z'
        producer = 'core'
        correlation_id = [guid]::NewGuid().ToString()
        data = @{ trip_id = '33333333-3333-4333-8333-333333333333'; cancelled_at = '2026-11-13T10:01:00Z' }
    } | ConvertTo-Json -Compress)

    Publish-RabbitEvent -Payload $payload
    $message = Invoke-RabbitAdmin @('get', 'messages', '--queue', 'ticketing.core.events.v1', '--count', '1', '--ack-mode', 'ack_requeue_false', '--non-interactive')

    if ($message -notmatch [regex]::Escape($eventId) -or $message -notmatch 'core.trip.cancelled') {
        throw 'NFR-COM-03: Event envelope was not preserved'
    }
}

Test-NfrCom02EventReachesBothConsumers
Test-NfrCom03EventContractIsPreserved
Write-Output 'NFR-COM-02 and NFR-COM-03 broker integration tests passed'
