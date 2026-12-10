"""Acceptance tests of the notification history against a real, migrated notification database,
reached with the application role as in the deployed topology (FR-NOT-06, FR-HIS-01, NFR-SEC-01,
NFR-DAT-03, NFR-COM-03; TD-003, TD-004, TD-007, TD-008 of add-notification-history, TD-003 of
accept-network-events-v2, TD-002 of accept-schedule-events-v2, TD-007 of
add-notification-time-windows).

Nothing in notification delivers notifications yet (#44), so the tests insert them through the
application role, the role delivery will use. Core is not running: tokens are verified with the
configured public key only."""

import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from notification.app import create_app
from notification.notifications.service import Position, encode_cursor
from testsupport import contracts
from testsupport.notification_api import UNREACHABLE
from testsupport.notifications import event_example, insert_notification, trip_past_midnight
from testsupport.tokens import NOW_AT, signer

pytestmark = pytest.mark.integration

LIST = "/api/v1/notifications"
ONE = "/api/v1/notifications/{notification_id}"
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

    responses = [
        (LIST, first),
        (LIST, client.get(LIST, query_string={"cursor": first.json["next_cursor"]},
                          headers=ana.headers)),
        (LIST, client.get(LIST, headers=rui.headers)),
        (LIST, client.get(LIST, query_string={"limit": 0}, headers=ana.headers)),
        (LIST, client.get(LIST)),
        (LIST, client.get(LIST, headers=staff)),
        (LIST, down.get(LIST, headers=ana.headers)),
        (ONE, client.get(url, headers=ana.headers)),
        (ONE, client.get(url, headers=rui.headers)),
        (ONE, client.get(f"{LIST}/not-a-uuid", headers=ana.headers)),
        (ONE, client.get(url)),
        (ONE, client.get(url, headers=staff)),
        (ONE, down.get(url, headers=ana.headers)),
    ]

    seen = set()
    for path, response in responses:
        problems = contracts.validate_response(
            path, "get", response.status_code, response.json,
            openapi=contracts.NOTIFICATION_OPENAPI,
        )
        assert problems == [], (path, response.status_code, problems)
        seen.add((path, response.status_code))
    document = contracts.load(contracts.NOTIFICATION_OPENAPI)
    documented = {
        (path, int(status))
        for path in (LIST, ONE)
        for status in document["paths"][path]["get"]["responses"]
    }
    assert seen == documented
