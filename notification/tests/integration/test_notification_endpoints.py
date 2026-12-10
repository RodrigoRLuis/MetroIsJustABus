"""Acceptance tests of the notification history against a real, migrated notification database,
reached with the application role as in the deployed topology (FR-NOT-06, FR-HIS-01, NFR-SEC-01,
NFR-DAT-03, NFR-COM-03; TD-003, TD-004, TD-007, TD-008 of add-notification-history, TD-003 of
accept-network-events-v2, TD-002 of accept-schedule-events-v2, TD-007 of
add-notification-time-windows), and the read state (FR-NOT-02, NFR-COM-05, NFR-COM-06,
NFR-PRF-01; TD-003, TD-004, TD-006 of add-notification-read-state).

Nothing in notification delivers notifications yet (#44), so the tests insert them through the
application role, the role delivery will use. Core is not running: tokens are verified with the
configured public key only."""

import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from notification.app import create_app
from notification.notifications.repository import NotificationRepository
from notification.notifications.service import Position, encode_cursor
from testsupport import contracts
from testsupport.notification_api import UNREACHABLE
from testsupport.notifications import event_example, insert_notification, trip_past_midnight
from testsupport.tokens import NOW_AT, signer

pytestmark = pytest.mark.integration

LIST = "/api/v1/notifications"
ONE = "/api/v1/notifications/{notification_id}"
MARK_ONE = "/api/v1/notifications/{notification_id}/read"
MARK_UP_TO = "/api/v1/notifications/read"
UNREAD_COUNT = "/api/v1/notifications/unread-count"
T0 = datetime(2026, 12, 7, 7, 0, tzinfo=timezone.utc)
LISBON_SUMMER = timezone(timedelta(hours=1))


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


@pytest.fixture
def client(notification_db):
    return create_app(
        database_url=notification_db.app_url, public_key=signer().public_pem, clock=lambda: NOW_AT
    ).test_client()


@pytest.fixture
def delivery(notification_db):
    # The application role with autocommit: what delivery (#44) will write with.
    with notification_db.connect_app(autocommit=True) as connection:
        yield connection


class Passenger:
    def __init__(self, client):
        self.client = client
        self.account_id = uuid.uuid4()
        self.headers = signer().headers(self.account_id)

    def page(self, limit=None, cursor=None):
        params = {key: value for key, value in (("limit", limit), ("cursor", cursor)) if value}
        response = self.client.get(LIST, query_string=params, headers=self.headers)
        assert response.status_code == 200, response.json
        return response.json

    def history(self, limit=None) -> list[dict]:
        """Every page, following next_cursor until it is null."""
        pages, cursor = [], None
        while True:
            page = self.page(limit, cursor)
            pages.append(page)
            cursor = page["next_cursor"]
            if cursor is None:
                return pages

    def get(self, notification_id):
        return self.client.get(f"{LIST}/{notification_id}", headers=self.headers)

    def mark(self, notification_id):
        return self.client.post(f"{LIST}/{notification_id}/read", headers=self.headers)

    def read_up_to(self, up_to) -> dict:
        up_to = up_to if isinstance(up_to, str) else instant(up_to)
        response = self.client.post(MARK_UP_TO, json={"up_to": up_to}, headers=self.headers)
        assert response.status_code == 200, response.json
        return response.json

    def unread(self) -> int:
        response = self.client.get(UNREAD_COUNT, headers=self.headers)
        assert response.status_code == 200, response.json
        return response.json["unread"]

    def read_at(self, notification_id):
        response = self.get(notification_id)
        assert response.status_code == 200, response.json
        return response.json["read_at"]


def instant(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def ids(items: list[dict]) -> list[str]:
    return [item["notification_id"] for item in items]


def deliver(connection, passenger, minutes: int, **fields) -> str:
    return str(insert_notification(
        connection, passenger.account_id, T0 + timedelta(minutes=minutes), **fields
    ))


def held(connection, passenger, seconds: float) -> tuple[str, datetime]:
    """A notification held until a moment just ahead of the database's clock."""
    until = connection.execute("SELECT now() + make_interval(secs => %s)", (seconds,)).fetchone()[0]
    return str(insert_notification(connection, passenger.account_id, until)), until


def wait_for_database_clock(connection, moment: datetime) -> None:
    deadline = time.monotonic() + 10
    while connection.execute("SELECT now()").fetchone()[0] < moment:
        assert time.monotonic() < deadline, "the database clock did not reach the held time"
        time.sleep(0.1)


def test_fr_not_06_list_returns_only_own_notifications_newest_first(client, delivery):
    ana, rui = Passenger(client), Passenger(client)
    first = deliver(delivery, ana, 0)
    third = deliver(delivery, ana, 2, change_type="core.trip.cancelled", event_type="cancellation")
    second = deliver(delivery, ana, 1)
    deliver(delivery, rui, 3)
    deliver(delivery, rui, 4)

    page = ana.page()

    assert ids(page["items"]) == [third, second, first]
    assert page["next_cursor"] is None
    assert len(rui.page()["items"]) == 2


def test_fr_not_06_paging_returns_every_notification_once(client, delivery):
    ana = Passenger(client)
    delivered = [deliver(delivery, ana, minutes) for minutes in range(40)]
    # Five delivered in the same instant: the id decides their order, and none may be lost.
    delivered += [deliver(delivery, ana, 20) for _ in range(5)]

    pages = ana.history(limit=20)

    assert [len(page["items"]) for page in pages] == [20, 20, 5]
    seen = [item for page in pages for item in page["items"]]
    assert sorted(ids(seen)) == sorted(delivered)
    order = [(item["delivered_at"], uuid.UUID(item["notification_id"])) for item in seen]
    assert order == sorted(order, reverse=True)


def test_fr_not_06_default_page_has_twenty_notifications(client, delivery):
    ana = Passenger(client)
    for minutes in range(21):
        deliver(delivery, ana, minutes)
    page = ana.page()
    assert len(page["items"]) == 20 and page["next_cursor"] is not None


def test_fr_not_06_notification_delivered_while_paging_is_not_repeated(client, delivery):
    ana = Passenger(client)
    older = [deliver(delivery, ana, minutes) for minutes in range(30)]
    first_page = ana.page(limit=20)

    newest = deliver(delivery, ana, 60)
    remaining, cursor = [], first_page["next_cursor"]
    while cursor:
        page = ana.page(limit=20, cursor=cursor)
        remaining += page["items"]
        cursor = page["next_cursor"]

    assert sorted(ids(first_page["items"]) + ids(remaining)) == sorted(older)
    assert newest not in ids(remaining)
    assert ids(ana.page(limit=20)["items"])[0] == newest


def test_fr_not_06_held_notification_not_listed_until_delivered(client, delivery):
    ana = Passenger(client)
    older = deliver(delivery, ana, 0)
    newer = deliver(delivery, ana, 1)
    waiting, until = held(delivery, ana, 1.5)

    # Neither the first page nor a page after a cursor shows it while it is held.
    first = ana.page(limit=1)
    assert ids(first["items"]) == [newer]
    assert ids(ana.page(limit=1, cursor=first["next_cursor"])["items"]) == [older]
    # Cursors are not signed: one made up with a later position does not show it either.
    made_up = encode_cursor(Position(until + timedelta(days=1), uuid.UUID(int=0)))
    assert ids(ana.page(cursor=made_up)["items"]) == [newer, older]

    wait_for_database_clock(delivery, until)

    # From its delivered_at it is the newest, at the top of a new first page.
    assert ids(ana.page()["items"]) == [waiting, newer, older]


def test_fr_not_06_held_notification_not_found_until_delivered(client, delivery):
    ana = Passenger(client)
    waiting, until = held(delivery, ana, 1.5)

    response = ana.get(waiting)
    assert response.status_code == 404
    assert response.json["error"]["code"] == "NOTIFICATION_NOT_FOUND"

    wait_for_database_clock(delivery, until)

    response = ana.get(waiting)
    assert response.status_code == 200
    assert response.json["notification_id"] == waiting
    assert datetime.fromisoformat(response.json["delivered_at"]) == until


def test_fr_not_06_new_notification_is_unread(client, delivery):
    ana = Passenger(client)
    notification_id = deliver(delivery, ana, 0)

    response = ana.get(notification_id)

    assert response.status_code == 200, response.json
    assert response.json["read_at"] is None
    assert [item["read_at"] for item in ana.page()["items"]] == [None]


def test_nfr_dat_03_read_at_returned_in_utc(client, delivery):
    # Marked read at 01:30 Lisbon winter time on the night the clocks go back: 01:30Z. Set through
    # the column the application may update; the endpoints that set it come with their own tests.
    ana = Passenger(client)
    delivered = datetime(2026, 10, 25, 0, 10, tzinfo=timezone.utc)
    notification_id = str(insert_notification(delivery, ana.account_id, delivered))
    delivery.execute(
        "UPDATE notifications SET read_at = '2026-10-25 01:30:00+00' WHERE id = %s",
        (notification_id,),
    )

    response = ana.get(notification_id)

    assert response.status_code == 200, response.json
    assert response.json["read_at"] == "2026-10-25T01:30:00Z"
    assert ana.page()["items"][0]["read_at"] == "2026-10-25T01:30:00Z"


def test_fr_not_06_empty_history(client):
    assert Passenger(client).page() == {"items": [], "next_cursor": None}


def test_fr_not_06_read_one_notification_with_delivered_at(client, delivery):
    ana = Passenger(client)
    event = event_example("core.disruption.registered")
    notification_id = deliver(
        delivery,
        ana,
        0,
        change_type="core.disruption.registered",
        event_type="diversion",
        event_id=uuid.UUID(event["event_id"]),
    )

    response = ana.get(notification_id)

    assert response.status_code == 200, response.json
    assert response.json == {
        "notification_id": notification_id,
        "event_type": "diversion",
        "change_type": "core.disruption.registered",
        "event_version": event["event_version"],
        "occurred_at": event["occurred_at"],
        "delivered_at": "2026-12-07T07:00:00Z",
        "read_at": None,
        "snapshot": event["data"],
    }
    assert response.json["snapshot"]["description"].startswith("Santos is not served")
    assert response.json in ana.page()["items"]


def test_nfr_sec_01_other_passengers_notification_returns_404(client, delivery):
    ana, rui = Passenger(client), Passenger(client)
    notification_id = deliver(delivery, ana, 0)

    foreign = rui.get(notification_id)
    unknown = rui.get(str(uuid.uuid4()))

    for response in (foreign, unknown):
        assert response.status_code == 404
        assert response.json["error"]["code"] == "NOTIFICATION_NOT_FOUND"
    assert foreign.json["error"]["message"] == unknown.json["error"]["message"]
    assert ana.get(notification_id).status_code == 200


def test_fr_not_06_read_v2_line_notification(client, delivery):
    ana = Passenger(client)
    event = event_example("core.line.updated", version=2)
    notification_id = deliver(
        delivery,
        ana,
        0,
        change_type="core.line.updated",
        event_type="schedule_change",
        event_id=uuid.UUID(event["event_id"]),
        version=2,
    )

    response = ana.get(notification_id)
    listed = client.get(LIST, headers=ana.headers)

    assert response.status_code == 200, response.json
    assert response.json["event_version"] == 2
    assert response.json["snapshot"] == event["data"]
    assert [stop["travel_minutes"] for stop in response.json["snapshot"]["stops"]] == [
        stop["travel_minutes"] for stop in event["data"]["stops"]
    ]
    assert listed.json["items"] == [response.json]
    for path, answer in ((ONE, response), (LIST, listed)):
        problems = contracts.validate_response(
            path, "get", answer.status_code, answer.json, openapi=contracts.NOTIFICATION_OPENAPI
        )
        assert problems == [], (path, problems)


def test_nfr_sec_01_other_passengers_v2_notification_returns_404(client, delivery):
    ana, rui = Passenger(client), Passenger(client)
    notification_id = deliver(
        delivery,
        ana,
        0,
        change_type="core.stop.updated",
        event_type="schedule_change",
        version=2,
    )

    foreign = rui.get(notification_id)
    unknown = rui.get(str(uuid.uuid4()))

    for response in (foreign, unknown):
        assert response.status_code == 404
        assert response.json["error"]["code"] == "NOTIFICATION_NOT_FOUND"
    assert foreign.json["error"]["message"] == unknown.json["error"]["message"]
    assert ana.get(notification_id).json["event_version"] == 2


def test_fr_not_06_read_v2_schedule_notification(client, delivery):
    ana = Passenger(client)
    event = event_example("core.schedule.published", version=2)
    notification_id = deliver(
        delivery,
        ana,
        0,
        change_type="core.schedule.published",
        event_type="schedule_change",
        event_id=uuid.UUID(event["event_id"]),
        version=2,
    )

    response = ana.get(notification_id)
    listed = client.get(LIST, headers=ana.headers)

    assert response.status_code == 200, response.json
    assert response.json["event_version"] == 2
    assert response.json["snapshot"] == event["data"]
    assert "outdated" not in response.json["snapshot"]
    assert listed.json["items"] == [response.json]
    for path, answer in ((ONE, response), (LIST, listed)):
        problems = contracts.validate_response(
            path, "get", answer.status_code, answer.json, openapi=contracts.NOTIFICATION_OPENAPI
        )
        assert problems == [], (path, problems)


def test_nfr_sec_01_other_passengers_v2_schedule_notification_returns_404(client, delivery):
    ana, rui = Passenger(client), Passenger(client)
    notification_id = deliver(
        delivery,
        ana,
        0,
        change_type="core.schedule.withdrawn",
        event_type="schedule_change",
        version=2,
    )

    foreign = rui.get(notification_id)
    unknown = rui.get(str(uuid.uuid4()))

    for response in (foreign, unknown):
        assert response.status_code == 404
        assert response.json["error"]["code"] == "NOTIFICATION_NOT_FOUND"
    assert foreign.json["error"]["message"] == unknown.json["error"]["message"]
    assert ana.get(notification_id).json["event_version"] == 2


def test_fr_his_01_later_change_keeps_earlier_notification(client, delivery):
    ana = Passenger(client)
    delayed = event_example("core.trip.delayed")["data"]
    cancelled = {**delayed, "status": "cancelled", "updated_at": "2026-12-07T07:40:00Z"}
    earlier = deliver(delivery, ana, 0, snapshot=delayed)
    before = ana.get(earlier).json

    later = deliver(
        delivery,
        ana,
        20,
        change_type="core.trip.cancelled",
        event_type="cancellation",
        snapshot=cancelled,
    )

    items = ana.page()["items"]
    assert ids(items) == [later, earlier]
    assert items[1] == before
    assert items[1]["snapshot"]["status"] == "scheduled"
    assert items[0]["snapshot"]["status"] == "cancelled"


def test_nfr_dat_03_notifications_across_dst_change_ordered_by_instant(
    client, delivery, notification_db
):
    # Sessions in Lisbon time: the instants must still come back in UTC and in instant order.
    with notification_db.connect_owner(autocommit=True) as owner:
        owner.execute(f'ALTER DATABASE "{notification_db.name}" SET timezone = \'Europe/Lisbon\'')
    ana = Passenger(client)
    # 2026-10-25: 01:30 happens twice in Lisbon, in summer time (00:30Z), then winter time (01:30Z).
    winter = str(insert_notification(
        delivery, ana.account_id, datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc)
    ))
    summer = str(insert_notification(
        delivery, ana.account_id, datetime(2026, 10, 25, 1, 30, tzinfo=LISBON_SUMMER)
    ))

    items = ana.page()["items"]

    assert ids(items) == [winter, summer]
    assert [item["delivered_at"] for item in items] == [
        "2026-10-25T01:30:00Z",
        "2026-10-25T00:30:00Z",
    ]


def test_nfr_dat_03_trip_past_midnight_snapshot_unchanged(client, delivery):
    ana = Passenger(client)
    trip = trip_past_midnight()
    notification_id = deliver(
        delivery, ana, 0, change_type="core.trip.updated", event_type="schedule_change",
        snapshot=trip,
    )

    snapshot = ana.get(notification_id).json["snapshot"]

    assert snapshot == trip
    assert snapshot["service_day"] == "2026-10-24"
    assert snapshot["stops"][-1]["local_time"] == "24:35"
    assert snapshot["stops"][-1]["scheduled_at"] == "2026-10-24T23:35:00Z"


def test_nfr_com_03_notification_endpoints_match_contract(client, delivery):
    ana, rui = Passenger(client), Passenger(client)
    staff = signer().headers(uuid.uuid4(), role="staff")
    down = create_app(
        database_url=UNREACHABLE, public_key=signer().public_pem, clock=lambda: NOW_AT
    ).test_client()
    for minutes, change_type, event_type in [
        (0, "core.trip.delayed", "delay"),
        (1, "core.disruption.registered", "diversion"),
        (2, "core.schedule.published", "schedule_change"),
        (3, "core.line.updated", "schedule_change"),
        (4, "core.stop.deactivated", "schedule_change"),
    ]:
        notification_id = deliver(delivery, ana, minutes, change_type=change_type,
                                  event_type=event_type)
    first = client.get(LIST, query_string={"limit": 2}, headers=ana.headers)
    url = f"{LIST}/{notification_id}"
    mark_url = f"{url}/read"
    up_to = {"up_to": "2026-12-07T07:02:00Z"}

    responses = [
        ("get", LIST, first),
        ("get", LIST, client.get(LIST, query_string={"cursor": first.json["next_cursor"]},
                                 headers=ana.headers)),
        ("get", LIST, client.get(LIST, headers=rui.headers)),
        ("get", LIST, client.get(LIST, query_string={"limit": 0}, headers=ana.headers)),
        ("get", LIST, client.get(LIST)),
        ("get", LIST, client.get(LIST, headers=staff)),
        ("get", LIST, down.get(LIST, headers=ana.headers)),
        ("get", ONE, client.get(url, headers=ana.headers)),
        ("get", ONE, client.get(url, headers=rui.headers)),
        ("get", ONE, client.get(f"{LIST}/not-a-uuid", headers=ana.headers)),
        ("get", ONE, client.get(url)),
        ("get", ONE, client.get(url, headers=staff)),
        ("get", ONE, down.get(url, headers=ana.headers)),
        ("post", MARK_ONE, client.post(mark_url, headers=ana.headers)),
        ("post", MARK_ONE, client.post(mark_url, headers=rui.headers)),
        ("post", MARK_ONE, client.post(f"{LIST}/not-a-uuid/read", headers=ana.headers)),
        ("post", MARK_ONE, client.post(mark_url)),
        ("post", MARK_ONE, client.post(mark_url, headers=staff)),
        ("post", MARK_ONE, down.post(mark_url, headers=ana.headers)),
        ("post", MARK_UP_TO, client.post(MARK_UP_TO, json=up_to, headers=ana.headers)),
        ("post", MARK_UP_TO, client.post(MARK_UP_TO, json={}, headers=ana.headers)),
        ("post", MARK_UP_TO, client.post(MARK_UP_TO, json=up_to)),
        ("post", MARK_UP_TO, client.post(MARK_UP_TO, json=up_to, headers=staff)),
        ("post", MARK_UP_TO, down.post(MARK_UP_TO, json=up_to, headers=ana.headers)),
        ("get", UNREAD_COUNT, client.get(UNREAD_COUNT, headers=ana.headers)),
        ("get", UNREAD_COUNT, client.get(UNREAD_COUNT)),
        ("get", UNREAD_COUNT, client.get(UNREAD_COUNT, headers=staff)),
        ("get", UNREAD_COUNT, down.get(UNREAD_COUNT, headers=ana.headers)),
        # After the marks, the history shows both read and unread notifications.
        ("get", LIST, client.get(LIST, headers=ana.headers)),
    ]

    seen = set()
    for method, path, response in responses:
        problems = contracts.validate_response(
            path, method, response.status_code, response.json,
            openapi=contracts.NOTIFICATION_OPENAPI,
        )
        assert problems == [], (method, path, response.status_code, problems)
        seen.add((method, path, response.status_code))
    read_states = {item["read_at"] is None for item in responses[-1][2].json["items"]}
    assert read_states == {True, False}
    document = contracts.load(contracts.NOTIFICATION_OPENAPI)
    documented = {
        (method, path, int(status))
        for path, method in [
            (LIST, "get"), (ONE, "get"), (MARK_ONE, "post"), (MARK_UP_TO, "post"),
            (UNREAD_COUNT, "get"),
        ]
        for status in document["paths"][path][method]["responses"]
    }
    assert seen == documented


# Read state (add-notification-read-state): one test per scenario of the three ADDED requirements.


def test_fr_not_06_mark_one_notification_read(client, delivery):
    ana = Passenger(client)
    notification_id = deliver(delivery, ana, 0)
    other = deliver(delivery, ana, 1)
    assert ana.unread() == 2

    response = ana.mark(notification_id)

    assert response.status_code == 200, response.json
    assert response.json["notification_id"] == notification_id
    read_at = datetime.fromisoformat(response.json["read_at"])
    assert read_at > T0
    assert {key: value for key, value in response.json.items() if key != "read_at"} == {
        key: value for key, value in ana.get(notification_id).json.items() if key != "read_at"
    }
    assert ana.unread() == 1
    assert ana.read_at(other) is None


def test_nfr_com_06_mark_read_twice_keeps_first_read_at(client, delivery):
    ana = Passenger(client)
    notification_id = deliver(delivery, ana, 0)
    first = ana.mark(notification_id)
    assert first.status_code == 200, first.json
    # The database clock moves on before the retry.
    wait_for_database_clock(
        delivery, datetime.fromisoformat(first.json["read_at"]) + timedelta(milliseconds=20)
    )

    again = ana.mark(notification_id)

    assert again.status_code == 200, again.json
    assert again.json == first.json
    assert ana.unread() == 0


def test_nfr_sec_01_mark_other_passengers_notification_returns_404(client, delivery):
    ana, rui = Passenger(client), Passenger(client)
    notification_id = deliver(delivery, ana, 0)

    foreign = rui.mark(notification_id)
    unknown = rui.mark(str(uuid.uuid4()))

    for response in (foreign, unknown):
        assert response.status_code == 404
        assert response.json["error"]["code"] == "NOTIFICATION_NOT_FOUND"
    assert foreign.json["error"]["message"] == unknown.json["error"]["message"]
    assert ana.read_at(notification_id) is None
    assert ana.unread() == 1


def test_nfr_sec_01_mark_read_statement_touches_only_own_notification(
    client, delivery, notification_db
):
    # The API's 404 rolls its transaction back anyway; the update itself is scoped to the account
    # too, so it never changes or locks another passenger's row (TD-004).
    ana, rui = Passenger(client), Passenger(client)
    notification_id = deliver(delivery, ana, 0)
    with notification_db.connect_app() as connection:
        repository = NotificationRepository(connection)
        assert repository.mark_read(rui.account_id, uuid.UUID(notification_id)) is None
        connection.commit()
    assert ana.read_at(notification_id) is None


def test_fr_not_06_mark_held_notification_returns_404(client, delivery):
    ana = Passenger(client)
    waiting, until = held(delivery, ana, 1.5)

    response = ana.mark(waiting)

    assert response.status_code == 404
    assert response.json["error"]["code"] == "NOTIFICATION_NOT_FOUND"
    wait_for_database_clock(delivery, until)
    assert ana.read_at(waiting) is None
    assert ana.unread() == 1


def test_fr_not_06_each_passenger_has_own_read_state(client, delivery):
    # The same core change, delivered to two subscribers of the same line.
    ana, rui = Passenger(client), Passenger(client)
    event_id = uuid.uuid4()
    anas = deliver(delivery, ana, 0, event_id=event_id)
    ruis = deliver(delivery, rui, 0, event_id=event_id)

    assert ana.mark(anas).status_code == 200

    assert ana.read_at(anas) is not None
    assert rui.read_at(ruis) is None
    assert (ana.unread(), rui.unread()) == (0, 1)


def test_fr_not_06_read_up_to_newest_clears_count(client, delivery):
    ana = Passenger(client)
    for minutes in range(4):
        deliver(delivery, ana, minutes)
    insert_notification(
        delivery, ana.account_id, T0 + timedelta(minutes=4, microseconds=512304)
    )
    newest = ana.page()["items"][0]["delivered_at"]
    assert newest == "2026-12-07T07:04:00.512304Z"

    # Web sends back the delivered_at it shows, to the microsecond.
    assert ana.read_up_to(newest) == {"unread": 0}

    assert all(item["read_at"] is not None for item in ana.page()["items"])
    assert ana.unread() == 0


def test_fr_not_06_read_up_to_leaves_later_notifications_unread(client, delivery):
    ana = Passenger(client)
    at_0800, at_0810, at_0820 = (deliver(delivery, ana, minutes) for minutes in (60, 70, 80))
    newest = insert_notification(
        delivery, ana.account_id, T0 + timedelta(minutes=90, microseconds=1)
    )

    assert ana.read_up_to(T0 + timedelta(minutes=70)) == {"unread": 2}
    # One microsecond before a delivery leaves that notification unread.
    assert ana.read_up_to(T0 + timedelta(minutes=90)) == {"unread": 1}

    assert ana.read_at(at_0800) is not None
    assert ana.read_at(at_0810) is not None
    assert ana.read_at(at_0820) is not None
    assert ana.read_at(str(newest)) is None


def test_nfr_sec_01_read_up_to_leaves_other_passengers_unread(client, delivery):
    ana, rui = Passenger(client), Passenger(client)
    for minutes in range(3):
        deliver(delivery, ana, minutes)
        deliver(delivery, rui, minutes)

    assert ana.read_up_to(T0 + timedelta(minutes=2)) == {"unread": 0}

    assert rui.unread() == 3
    assert all(item["read_at"] is None for item in rui.page()["items"])


def test_fr_not_06_future_up_to_leaves_held_notification_unread(client, delivery):
    ana = Passenger(client)
    delivered = deliver(delivery, ana, 0)
    waiting, until = held(delivery, ana, 1.5)

    assert ana.read_up_to(until + timedelta(hours=2)) == {"unread": 0}

    assert ana.read_at(delivered) is not None
    wait_for_database_clock(delivery, until)
    assert ana.read_at(waiting) is None
    assert ana.unread() == 1


def test_nfr_dat_03_read_up_to_on_night_clocks_go_back(client, delivery):
    # 01:30 in Lisbon twice on 2026-10-25: summer time (00:30Z), then winter time (01:30Z).
    ana = Passenger(client)
    summer = insert_notification(
        delivery, ana.account_id, datetime(2026, 10, 25, 1, 30, tzinfo=LISBON_SUMMER)
    )
    winter = insert_notification(
        delivery, ana.account_id, datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc)
    )

    assert ana.read_up_to("2026-10-25T00:30:00Z") == {"unread": 1}

    assert ana.read_at(str(summer)) is not None
    assert ana.read_at(str(winter)) is None


@pytest.mark.parametrize("operation", ["mark_read", "mark_read_up_to"])
def test_nfr_com_06_concurrent_read_up_to_sets_read_at_once(
    client, delivery, notification_db, operation
):
    # Two requests at once, each in its own transaction as the API runs them (TD-004). The first
    # holds the row locks until it commits; the second waits, then finds read_at set and skips.
    ana = Passenger(client)
    notification_ids = [deliver(delivery, ana, minutes) for minutes in range(3)]

    def mark(connection):
        repository = NotificationRepository(connection)
        if operation == "mark_read":
            repository.mark_read(ana.account_id, uuid.UUID(notification_ids[0]))
        else:
            repository.mark_read_up_to(ana.account_id, T0 + timedelta(hours=1))
        return repository.count_unread(ana.account_id)

    with notification_db.connect_app() as first, notification_db.connect_app() as second:
        mark(first)
        counts = []
        racer = threading.Thread(target=lambda: (counts.append(mark(second)), second.commit()))
        racer.start()
        # The second update is blocked on the first one's row locks.
        racer.join(0.5)
        assert racer.is_alive()
        first_read = sorted(
            first.execute(
                "SELECT id, read_at FROM notifications WHERE account_id = %s", (ana.account_id,)
            ).fetchall()
        )
        first.commit()
        racer.join(5)
        assert not racer.is_alive()

    stored = sorted(
        delivery.execute(
            "SELECT id, read_at FROM notifications WHERE account_id = %s", (ana.account_id,)
        ).fetchall()
    )
    assert stored == first_read
    assert counts == [ana.unread()]
    # A later retry through the API changes nothing either.
    if operation == "mark_read_up_to":
        assert ana.read_up_to(T0 + timedelta(hours=1)) == {"unread": 0}
    else:
        again = ana.mark(notification_ids[0]).json["read_at"]
        assert again == instant(first_read_at(stored, notification_ids[0]))
    assert sorted(
        delivery.execute(
            "SELECT id, read_at FROM notifications WHERE account_id = %s", (ana.account_id,)
        ).fetchall()
    ) == stored


def first_read_at(rows, notification_id):
    return next(read_at for row_id, read_at in rows if str(row_id) == notification_id)


def test_fr_not_06_unread_count(client, delivery):
    ana, rui = Passenger(client), Passenger(client)
    notification_ids = [deliver(delivery, ana, minutes) for minutes in range(5)]
    for notification_id in notification_ids[:2]:
        assert ana.mark(notification_id).status_code == 200
    deliver(delivery, rui, 0)

    assert ana.unread() == 3
    assert rui.unread() == 1


def test_fr_not_06_unread_count_without_notifications(client):
    response = client.get(UNREAD_COUNT, headers=Passenger(client).headers)
    assert response.status_code == 200
    assert response.json == {"unread": 0}


def test_fr_not_06_held_notification_counts_once_delivered(client, delivery):
    ana = Passenger(client)
    _, until = held(delivery, ana, 1.5)

    assert ana.unread() == 0
    wait_for_database_clock(delivery, until)
    assert ana.unread() == 1


def test_nfr_prf_01_unread_count_long_history(client, delivery, notification_db):
    ana = Passenger(client)
    delivery.execute(
        "INSERT INTO notifications (account_id, event_id, event_type, change_type, event_version,"
        " occurred_at, delivered_at, snapshot)"
        " SELECT %s, gen_random_uuid(), 'delay', 'core.trip.delayed', 1, %s,"
        " %s - make_interval(mins => n), '{}'::jsonb FROM generate_series(1, 10000) AS n",
        (ana.account_id, T0 - timedelta(days=30), T0),
    )
    # All but the 50 newest are read.
    delivery.execute(
        "UPDATE notifications SET read_at = delivered_at WHERE account_id = %s"
        " AND delivered_at < %s - make_interval(mins => 50)",
        (ana.account_id, T0),
    )
    with notification_db.connect_owner(autocommit=True) as owner:
        owner.execute("ANALYZE notifications")
    plan = "\n".join(
        row[0]
        for row in delivery.execute(
            "EXPLAIN SELECT count(*) FROM notifications"
            " WHERE account_id = %s AND read_at IS NULL AND delivered_at <= now()",
            (ana.account_id,),
        )
    )
    assert "notifications_account_unread_idx" in plan, plan

    started = time.perf_counter()
    count = ana.unread()
    elapsed = time.perf_counter() - started

    assert count == 50
    assert elapsed < 0.5, elapsed


def test_nfr_com_05_mark_read_database_unavailable_changes_nothing(
    client, delivery, notification_db
):
    # The table is locked, so every statement waits past the statement timeout: 503, as for a
    # database that does not answer in time, and the transaction leaves nothing behind.
    ana = Passenger(client)
    notification_ids = [deliver(delivery, ana, minutes) for minutes in range(3)]
    requests = [
        ("post", f"{LIST}/{notification_ids[0]}/read", None),
        ("post", MARK_UP_TO, {"up_to": "2026-12-07T08:00:00Z"}),
        ("get", UNREAD_COUNT, None),
    ]
    headers = {**ana.headers, "X-Correlation-Id": "read-state-down"}
    with notification_db.connect_owner() as owner:
        owner.execute("LOCK TABLE notifications IN ACCESS EXCLUSIVE MODE")
        responses = [
            client.open(url, method=method.upper(), json=body, headers=headers)
            for method, url, body in requests
        ]
        owner.rollback()

    for response in responses:
        assert response.status_code == 503, response.json
        assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
        assert response.json["error"]["correlation_id"] == "read-state-down"
    assert ana.unread() == 3
    assert all(item["read_at"] is None for item in ana.page()["items"])
