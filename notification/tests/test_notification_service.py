"""Notification history rules without a database (FR-NOT-06, NFR-DAT-03; TD-002, TD-003, TD-007,
TD-008 of add-notification-history; TD-004, TD-008 of add-notification-read-state)."""

import base64
import json
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from notification.notifications.service import (
    CursorInvalid,
    NotificationNotFound,
    NotificationService,
    Position,
    decode_cursor,
    encode_cursor,
)
from testsupport.contracts import NOTIFICATION_OPENAPI, load

DELIVERED = datetime(2026, 12, 7, 7, 20, 41, 512304, tzinfo=timezone.utc)
LISBON_SUMMER = timezone(timedelta(hours=1))


class FakeStore:
    """In-memory store with the database's order: delivered_at, then id, both descending. now
    stands for the database's clock, which decides delivery and stamps read_at."""

    def __init__(self, now: datetime = DELIVERED + timedelta(hours=1)):
        self.rows: list[dict] = []
        self.calls: list[tuple] = []
        self.now = now

    def add(self, account_id, delivered_at, **fields) -> dict:
        row = {
            "id": uuid.uuid4(),
            "account_id": account_id,
            "event_type": "delay",
            "change_type": "core.trip.delayed",
            "event_version": 1,
            "occurred_at": delivered_at - timedelta(seconds=40),
            "delivered_at": delivered_at,
            "read_at": None,
            "snapshot": {"trip_id": "5703a225-fc60-4845-a289-0cd028558b74"},
            **fields,
        }
        self.rows.append(row)
        return row

    def list_notifications(self, account_id, after, limit):
        self.calls.append((account_id, after, limit))
        rows = sorted(
            (row for row in self.rows if row["account_id"] == account_id),
            key=lambda row: (row["delivered_at"], row["id"]),
            reverse=True,
        )
        if after is not None:
            rows = [
                row
                for row in rows
                if (row["delivered_at"], row["id"]) < (after.delivered_at, after.notification_id)
            ]
        return rows[:limit]

    def find_notification(self, account_id, notification_id):
        return next(
            (
                row
                for row in self.rows
                if row["id"] == notification_id and row["account_id"] == account_id
            ),
            None,
        )

    def visible_unread(self, account_id):
        return [
            row
            for row in self.rows
            if row["account_id"] == account_id
            and row["delivered_at"] <= self.now
            and row["read_at"] is None
        ]

    def mark_read(self, account_id, notification_id):
        for row in self.visible_unread(account_id):
            if row["id"] == notification_id:
                row["read_at"] = self.now
        row = self.find_notification(account_id, notification_id)
        return row if row is not None and row["delivered_at"] <= self.now else None

    def mark_read_up_to(self, account_id, up_to):
        for row in self.visible_unread(account_id):
            if row["delivered_at"] <= min(up_to, self.now):
                row["read_at"] = self.now

    def count_unread(self, account_id):
        return len(self.visible_unread(account_id))


def follow(service, account_id, limit):
    pages, after = [], None
    while True:
        page = service.list_page(account_id, after, limit)
        pages.append(page)
        if page["next_cursor"] is None:
            return pages
        after = decode_cursor(page["next_cursor"])


def test_fr_not_06_next_cursor_only_when_more_notifications_remain():
    store, account = FakeStore(), uuid.uuid4()
    for minute in range(5):
        store.add(account, DELIVERED + timedelta(minutes=minute))
    service = NotificationService(store)

    pages = follow(service, account, limit=2)

    assert [len(page["items"]) for page in pages] == [2, 2, 1]
    assert [page["next_cursor"] is None for page in pages] == [False, False, True]
    # The service asks for one row more than the page, to know whether a next page exists.
    assert [limit for _, _, limit in store.calls] == [3, 3, 3]
    delivered = [item["delivered_at"] for page in pages for item in page["items"]]
    assert delivered == sorted(delivered, reverse=True) and len(set(delivered)) == 5

    exactly_one_page = service.list_page(account, None, 5)
    assert len(exactly_one_page["items"]) == 5 and exactly_one_page["next_cursor"] is None


def test_fr_not_06_empty_history_has_no_next_cursor():
    page = NotificationService(FakeStore()).list_page(uuid.uuid4(), None, 20)
    assert page == {"items": [], "next_cursor": None}


def test_fr_not_06_same_delivery_instant_is_ordered_by_id_without_gaps():
    store, account = FakeStore(), uuid.uuid4()
    for _ in range(5):
        store.add(account, DELIVERED)
    pages = follow(NotificationService(store), account, limit=2)
    ids = [item["notification_id"] for page in pages for item in page["items"]]
    assert sorted(ids) == sorted(str(row["id"]) for row in store.rows)
    assert ids == sorted(ids, key=uuid.UUID, reverse=True)


def test_fr_not_06_cursor_round_trip_keeps_position():
    position = Position(DELIVERED, uuid.uuid4())
    assert decode_cursor(encode_cursor(position)) == position
    # The same instant given in another offset encodes to the same cursor.
    local = Position(DELIVERED.astimezone(LISBON_SUMMER), position.notification_id)
    assert encode_cursor(local) == encode_cursor(position)


def test_fr_not_06_contract_example_cursor_is_one_notification_issues():
    page = load(NOTIFICATION_OPENAPI)["paths"]["/api/v1/notifications"]["get"]["responses"]["200"]
    example = page["content"]["application/json"]["example"]
    last = example["items"][-1]
    position = decode_cursor(example["next_cursor"])
    assert position == Position(
        datetime.fromisoformat(last["delivered_at"]), uuid.UUID(last["notification_id"])
    )
    assert encode_cursor(position) == example["next_cursor"]


def forged(payload) -> str:
    raw = json.dumps(payload).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


VALID_ID = "23ff8093-e467-4e7d-96be-0693c1ceac14"


@pytest.mark.parametrize(
    "value",
    [
        "not-a-cursor",
        "eyJ2IjoxfQ==",  # padded
        "eyJ2Ijox!fQ",  # a character outside base64url
        "a" * 257,
        forged([1, "2026-12-07T07:20:41Z", VALID_ID]),
        forged({"v": 2, "d": "2026-12-07T07:20:41Z", "n": VALID_ID}),
        forged({"v": True, "d": "2026-12-07T07:20:41Z", "n": VALID_ID}),
        forged({"v": "1", "d": "2026-12-07T07:20:41Z", "n": VALID_ID}),
        forged({"v": 1, "d": "2026-12-07T07:20:41", "n": VALID_ID}),
        forged({"v": 1, "d": "yesterday", "n": VALID_ID}),
        forged({"v": 1, "d": 1796628041, "n": VALID_ID}),
        forged({"v": 1, "d": "2026-12-07T07:20:41Z", "n": "x"}),
        forged({"v": 1, "d": "2026-12-07T07:20:41Z", "n": VALID_ID.upper()}),
        forged({"v": 1, "d": "2026-12-07T07:20:41Z", "n": VALID_ID, "a": "other account"}),
        forged({"v": 1, "d": "2026-12-07T07:20:41Z"}),
        base64.urlsafe_b64encode(b"\xff\xfe\xfd").decode("ascii"),
    ],
)
def test_fr_not_06_cursor_not_issued_by_notification_is_invalid(value):
    with pytest.raises(CursorInvalid):
        decode_cursor(value)


def test_fr_not_06_missing_or_foreign_notification_raises_not_found():
    store, account, other_account = FakeStore(), uuid.uuid4(), uuid.uuid4()
    foreign = store.add(other_account, DELIVERED)
    service = NotificationService(store)
    with pytest.raises(NotificationNotFound):
        service.get(account, foreign["id"])
    with pytest.raises(NotificationNotFound):
        service.get(account, uuid.uuid4())
    assert service.get(other_account, foreign["id"])["notification_id"] == str(foreign["id"])


def test_fr_not_06_notification_shape_carries_no_text():
    store, account = FakeStore(), uuid.uuid4()
    row = store.add(account, DELIVERED)
    shown = NotificationService(store).get(account, row["id"])
    assert shown == {
        "notification_id": str(row["id"]),
        "event_type": "delay",
        "change_type": "core.trip.delayed",
        "event_version": 1,
        "occurred_at": "2026-12-07T07:20:01.512304Z",
        "delivered_at": "2026-12-07T07:20:41.512304Z",
        "read_at": None,
        "snapshot": {"trip_id": "5703a225-fc60-4845-a289-0cd028558b74"},
    }


def test_nfr_dat_03_instants_returned_in_utc_with_z():
    store, account = FakeStore(), uuid.uuid4()
    # 01:30 Lisbon summer time on the night the clocks go back is 00:30 UTC.
    row = store.add(
        account,
        datetime(2026, 10, 25, 1, 30, tzinfo=LISBON_SUMMER),
        occurred_at=datetime(2026, 10, 25, 1, 29, 30, tzinfo=LISBON_SUMMER),
    )
    shown = NotificationService(store).get(account, row["id"])
    assert shown["delivered_at"] == "2026-10-25T00:30:00Z"
    assert shown["occurred_at"] == "2026-10-25T00:29:30Z"


def test_nfr_dat_03_read_at_returned_in_utc():
    # 01:30 happens twice in Lisbon on 2026-10-25: first in summer time (fold 0, 00:30Z), then in
    # winter time (fold 1, 01:30Z). read_at keeps the instant, whichever 01:30 it was.
    store, account, lisbon = FakeStore(), uuid.uuid4(), ZoneInfo("Europe/Lisbon")
    service = NotificationService(store)
    delivered = datetime(2026, 10, 25, 0, 10, tzinfo=timezone.utc)
    summer = store.add(account, delivered, read_at=datetime(2026, 10, 25, 1, 30, tzinfo=lisbon))
    winter = store.add(
        account, delivered, read_at=datetime(2026, 10, 25, 1, 30, fold=1, tzinfo=lisbon)
    )
    assert service.get(account, summer["id"])["read_at"] == "2026-10-25T00:30:00Z"
    assert service.get(account, winter["id"])["read_at"] == "2026-10-25T01:30:00Z"


def test_fr_not_06_mark_read_returns_the_notification_with_read_at():
    store, account = FakeStore(), uuid.uuid4()
    row = store.add(account, DELIVERED)
    service = NotificationService(store)

    marked = service.mark_read(account, row["id"])

    assert marked["read_at"] == "2026-12-07T08:20:41.512304Z"
    assert {key: value for key, value in marked.items() if key != "read_at"} == {
        key: value for key, value in service.get(account, row["id"]).items() if key != "read_at"
    }
    assert service.unread_count(account) == {"unread": 0}


def test_nfr_com_06_mark_read_again_keeps_first_read_at():
    store, account = FakeStore(), uuid.uuid4()
    row = store.add(account, DELIVERED)
    service = NotificationService(store)
    first = service.mark_read(account, row["id"])
    store.now += timedelta(minutes=5)

    assert service.mark_read(account, row["id"]) == first


def test_fr_not_06_mark_read_of_foreign_unknown_or_held_notification_raises_not_found():
    store, account, other_account = FakeStore(), uuid.uuid4(), uuid.uuid4()
    foreign = store.add(other_account, DELIVERED)
    waiting = store.add(account, store.now + timedelta(minutes=10))
    service = NotificationService(store)
    for notification_id in (foreign["id"], waiting["id"], uuid.uuid4()):
        with pytest.raises(NotificationNotFound):
            service.mark_read(account, notification_id)
    assert foreign["read_at"] is None and waiting["read_at"] is None


def test_fr_not_06_mark_read_up_to_answers_the_count_left():
    store, account = FakeStore(), uuid.uuid4()
    for minutes in (0, 10, 20):
        store.add(account, DELIVERED + timedelta(minutes=minutes))
    service = NotificationService(store)

    assert service.mark_read_up_to(account, DELIVERED + timedelta(minutes=10)) == {"unread": 1}
    assert service.mark_read_up_to(account, DELIVERED + timedelta(days=1)) == {"unread": 0}
