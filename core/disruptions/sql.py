"""SQL fragments of disruptions that core/network also uses. This module imports nothing, so
core/network/repository.py can use them while core/disruptions/repository.py imports the network
repository's locks (TD-008 of add-disruption-management) without an import cycle."""

# Active or planned: neither resolved nor withdrawn, and the window has not ended. The one
# definition of "open" (TD-005): core/network's stop_in_use builds its disruption check from it,
# so queries using it alias disruptions as `d` and pass `now`.
OPEN = (
    "d.withdrawn_at IS NULL AND d.resolved_at IS NULL"
    " AND (d.ends_at IS NULL OR d.ends_at > %(now)s)"
)
