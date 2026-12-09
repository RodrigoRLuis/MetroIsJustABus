from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ticketing.backfill import DependencyUnavailable
from ticketing.catalogue import KeyConflict
from ticketing.ticket_lifecycle import TicketLifecycle
from ticketing.trip_read_model import resolve_trip


class TicketNotFound(LookupError):
    pass


class StopOutsideTrip(ValueError):
    pass


@dataclass(frozen=True)
class BoardingRequest:
    ticket_id: UUID
    trip_id: UUID
    stop_id: UUID
    submitted_at: datetime


@dataclass(frozen=True)
class BoardingTrip:
    line_id: UUID
    status: str
    starts_at: datetime
    ends_at: datetime


def replay(intent, previous):
    original = BoardingRequest(
        previous["ticket_id"],
        previous["trip_id"],
        previous["stop_id"],
        previous["submitted_at"] or previous["validated_at"],
    )
    if original != intent:
        raise KeyConflict()
    return previous


def boarding_trip(snapshot, stop_id):
    try:
        line_id = UUID(snapshot["line_id"])
        status = snapshot["status"]
        if status not in ("scheduled", "cancelled", "withdrawn"):
            raise ValueError
        served_stops = []
        for stop in snapshot["stops"]:
            skipped = stop["not_served"]
            if not isinstance(skipped, bool):
                raise ValueError
            served_id = stop["alternative_stop_id"] if skipped else stop["stop_id"]
            if served_id is not None:
                instant = datetime.fromisoformat(stop["expected_at"].replace("Z", "+00:00"))
                if instant.utcoffset() is None:
                    raise ValueError
                served_stops.append((UUID(served_id), instant))
        if not snapshot["stops"]:
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise DependencyUnavailable("Trip boarding information is unavailable") from error
    if not any(identifier == stop_id for identifier, _ in served_stops[:-1]):
        raise StopOutsideTrip()
    return BoardingTrip(line_id, status, served_stops[0][1], served_stops[-1][1])


def rejection_reason(lifecycle, instant, trip):
    if trip.status != "scheduled":
        return f"TRIP_{trip.status.upper()}"
    if not trip.starts_at <= instant < trip.ends_at:
        return "TRIP_OUTSIDE_BOARDING_WINDOW"
    state = lifecycle.state_at(instant)
    if state != "issued":
        return f"TICKET_{state.upper()}"
    if instant < lifecycle.valid_from:
        return "TICKET_NOT_YET_VALID"
    return None


def validation_history(repository, *, limit, after, **filters):
    rows, accepted, rejected = repository.history(limit=limit + 1, after=after, **filters)
    if len(rows) <= limit:
        return rows, accepted, rejected, None
    last = rows[limit - 1]
    return rows[:limit], accepted, rejected, (last["validated_at"], last["validation_id"])


class ValidationService:
    def __init__(self, repository, trips, backfill, clock):
        self.repository = repository
        self.trips = trips
        self.backfill = backfill
        self.clock = clock

    def validate(self, account, key, intent, correlation_id):
        with self.repository.transaction() as transaction:
            previous = transaction.find_decision(account, key)
            if previous is not None:
                return replay(intent, previous)
            if transaction.find_ticket(account, intent.ticket_id) is None:
                raise TicketNotFound()

        # A cold trip may require a network request. Keep it outside the ticket lock.
        trip = resolve_trip(self.trips, self.backfill, intent.trip_id, correlation_id)
        with self.repository.transaction() as transaction:
            ticket = transaction.find_ticket(account, intent.ticket_id, lock=True)
            previous = transaction.find_decision(account, key)
            if previous is not None:
                return replay(intent, previous)
            if ticket is None:
                raise TicketNotFound()
            boarding = boarding_trip(trip["payload"], intent.stop_id)
            instant = self.clock()
            lifecycle = TicketLifecycle(
                ticket["state"], ticket["remaining_journeys"], ticket["valid_from"],
                ticket["valid_until"],
            )
            reason = rejection_reason(lifecycle, instant, boarding)
            decision = transaction.record(account, key, intent, boarding.line_id, instant, reason)
            if decision is None:
                return replay(intent, transaction.find_decision(account, key))
            if reason is None:
                transaction.consume(account, intent.ticket_id, lifecycle.consume(instant))
            return decision
