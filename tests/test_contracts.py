import json
from pathlib import Path


def test_event_contract_is_valid_json_schema_document():
    path = Path("contracts/events/core-event-v1.schema.json")
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["$id"].endswith("core-event-v1.schema.json")
    assert "event_id" in document["required"]
