$ErrorActionPreference = 'Stop'

function Invoke-RabbitAdmin {
    param([string[]]$Arguments)

    & docker compose exec -T rabbitmq rabbitmqadmin --username metro --password change-me --vhost / @Arguments 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "rabbitmqadmin failed with exit code $LASTEXITCODE"
    }
}

function Clear-Queue {
    param([string]$Queue)

    Invoke-RabbitAdmin @('get', 'messages', '--queue', $Queue, '--count', '100', '--ack-mode', 'ack_requeue_false', '--non-interactive') | Out-Null
}

Clear-Queue -Queue 'ticketing.core.events.v1'
Clear-Queue -Queue 'notification.core.events.v1'
$eventId = [guid]::NewGuid().ToString()
$payload = (@{
    event_id = $eventId
    event_type = 'core.trip.cancelled'
    event_version = 1
    occurred_at = '2026-11-13T13:00:00Z'
    producer = 'core'
    correlation_id = [guid]::NewGuid().ToString()
    data = @{ trip_id = '33333333-3333-4333-8333-333333333333'; cancelled_at = '2026-11-13T13:00:00Z' }
} | ConvertTo-Json -Compress)
$encodedPayload = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($payload))
& docker compose exec -T rabbitmq /usr/local/bin/publish-persistent.sh $encodedPayload 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'NFR-AVL-02: event publish failed' }

$blockedConsumer = Invoke-RabbitAdmin @('get', 'messages', '--queue', 'ticketing.core.events.v1', '--count', '1', '--ack-mode', 'reject_requeue_true', '--non-interactive')
$availableConsumer = Invoke-RabbitAdmin @('get', 'messages', '--queue', 'notification.core.events.v1', '--count', '1', '--ack-mode', 'ack_requeue_false', '--non-interactive')

if ($availableConsumer -notmatch [regex]::Escape($eventId)) {
    throw 'NFR-AVL-02: Notification delivery was blocked by Ticketing acknowledgement failure'
}
if ($blockedConsumer -notmatch [regex]::Escape($eventId)) {
    throw 'NFR-COM-06: Ticketing failure did not expose the redelivered event'
}

Invoke-RabbitAdmin @('get', 'messages', '--queue', 'ticketing.core.events.v1', '--count', '1', '--ack-mode', 'ack_requeue_false', '--non-interactive') | Out-Null
Write-Output 'NFR-AVL-02 and NFR-COM-06 queue isolation test passed'
