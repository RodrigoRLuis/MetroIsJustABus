"""Delivery channels. A channel has a `name` and `deliver(notification, timeout_seconds)`.

`deliver` returns when the notification reached the passenger and raises otherwise. A channel
with an external effect must send `notification_id` as its Idempotency-Key (ADR-004).
"""

from typing import Any


class InAppChannel:
    name = "in_app"

    def deliver(self, notification: dict[str, Any], timeout_seconds: float) -> None:
        # The stored notification is what the web app reads, so there is nothing to send:
        # recording it as delivered is the delivery.
        return None


def default_channels() -> dict[str, Any]:
    return {channel.name: channel for channel in (InAppChannel(),)}
