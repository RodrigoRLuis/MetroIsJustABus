import base64
import binascii
import json
import re
from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID

from platform_common.runtime import utc_instant
from ticketing.catalogue import InvalidInput

TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def identifier(value):
    if not isinstance(value, str):
        raise ValueError
    result = UUID(value)
    if str(result) != value.lower():
        raise ValueError
    return result


def timestamp(value):
    if not isinstance(value, str) or not TIMESTAMP.fullmatch(value):
        raise ValueError
    return datetime.fromisoformat(value.upper().replace("Z", "+00:00")).astimezone(timezone.utc)


def parse_limit(value):
    if value is None:
        return 50
    if re.fullmatch(r"[0-9]{1,3}", value) and 1 <= int(value) <= 100:
        return int(value)
    raise InvalidInput("Limit must be an integer from 1 to 100.")


def query_digest(filters, limit):
    payload = json.dumps({**filters, "limit": limit}, sort_keys=True, default=str)
    return sha256(payload.encode()).hexdigest()


def encode_cursor(position, digest):
    instant, item_id = position
    payload = json.dumps([1, digest, utc_instant(instant), str(item_id)])
    return base64.urlsafe_b64encode(payload.encode()).decode("ascii").rstrip("=")


def decode_cursor(value, digest, error_message):
    if value is None:
        return None
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", value):
            raise ValueError
        raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
        payload = json.loads(raw)
        if not isinstance(payload, list) or len(payload) != 4 or payload[:2] != [1, digest]:
            raise ValueError
        position = timestamp(payload[2]), identifier(payload[3])
        if encode_cursor(position, digest) != value:
            raise ValueError
        return position
    except (binascii.Error, ValueError, OverflowError) as error:
        raise InvalidInput(error_message) from error
