"""Quick consistency check: topology.py constants match definitions.json."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "shared"))

from platform_common.topology import (
    ALL_QUEUES,
    EXCHANGE,
    NOTIFICATION_QUEUE,
    NOTIFICATION_RETRY_EXCHANGE,
    NOTIFICATION_RETRY_QUEUE,
    RETRY_TTL_MS,
    TICKETING_QUEUE,
    TICKETING_RETRY_EXCHANGE,
    TICKETING_RETRY_QUEUE,
)

defs_path = Path(__file__).parents[1] / "broker" / "definitions.json"
with open(defs_path) as f:
    defs = json.load(f)

exchange_names = {e["name"] for e in defs["exchanges"]}
for name in [EXCHANGE, TICKETING_RETRY_EXCHANGE, NOTIFICATION_RETRY_EXCHANGE]:
    assert name in exchange_names, f"Exchange {name} missing"

queue_names = {q["name"] for q in defs["queues"]}
for name in ALL_QUEUES:
    assert name in queue_names, f"Queue {name} missing"

for q in defs["queues"]:
    if q["name"] in (TICKETING_RETRY_QUEUE, NOTIFICATION_RETRY_QUEUE):
        actual_ttl = q["arguments"]["x-message-ttl"]
        assert actual_ttl == RETRY_TTL_MS, f"TTL mismatch: {actual_ttl} != {RETRY_TTL_MS}"

binding_dests = {b["destination"] for b in defs["bindings"] if b["source"] == EXCHANGE}
assert TICKETING_QUEUE in binding_dests, "Ticketing binding missing"
assert NOTIFICATION_QUEUE in binding_dests, "Notification binding missing"

print("All consistency checks passed")
print(f"  Exchanges: {sorted(exchange_names)}")
print(f"  Queues: {sorted(queue_names)}")
print(f"  Bindings from {EXCHANGE}: {sorted(binding_dests)}")
print(f"  Retry TTL: {RETRY_TTL_MS}ms")
