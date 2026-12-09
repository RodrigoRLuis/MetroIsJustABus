import logging
from datetime import datetime, timezone

from ticketing.backfill import DependencyUnavailable
from ticketing.trip_read_model import resolve_trip

logger = logging.getLogger(__name__)


def capacity_from(payload):
    capacity = payload.get("capacity") if isinstance(payload, dict) else None
    if type(capacity) is not int or capacity < 1:
        raise DependencyUnavailable("Trip capacity is unavailable")
    return capacity


class OccupancyService:
    def __init__(self, repository, backfill, clock=lambda: datetime.now(timezone.utc)):
        self.repository = repository
        self.backfill = backfill
        self.clock = clock

    def current(self, trip_id, correlation_id):
        trip = resolve_trip(self.repository, self.backfill, trip_id, correlation_id)
        capacity = capacity_from(trip["payload"])
        estimate = self.repository.projected_boardings(trip_id)
        terminal_recorded_at = estimate["terminal_recorded_at"]
        terminal_at = trip["terminal_at"]
        if terminal_recorded_at is not None or (
            terminal_at is not None
            and terminal_at.astimezone(timezone.utc) <= self.clock().astimezone(timezone.utc)
        ):
            return {
                "observed_at": terminal_recorded_at or terminal_at,
                "capacity": capacity,
                "occupancy": 0,
            }
        observed_at = estimate["observed_at"] or trip["source_occurred_at"]
        return {
            "observed_at": max(
                observed_at.astimezone(timezone.utc),
                trip["source_occurred_at"].astimezone(timezone.utc),
            ),
            "capacity": capacity,
            "occupancy": min(estimate["boardings"], capacity),
        }

    def history(self, trip_id, start, end, correlation_id):
        resolve_trip(self.repository, self.backfill, trip_id, correlation_id)
        return self.repository.history(trip_id, start, end)


class OccupancyProjector:
    def __init__(self, repository):
        self.repository = repository
        self.after = (None, None)
        self.after_terminal = (None, None)

    def project_batch(self, limit=32):
        pending = self.repository.pending_validations(limit, self.after)
        for row in pending:
            try:
                self.project_boarding(row["validation_id"])
            except Exception as error:
                # The failed transaction rolls back without preventing other boardings.
                logger.warning("Occupancy boarding projection failed (%s)", type(error).__name__)
        # Skip past a full batch even when its rows all failed. Wrap at the end so
        # failed rows can be retried without starving other trips.
        if pending and len(pending) == limit:
            last = pending[-1]
            self.after = (last["validated_at"], last["validation_id"])
        else:
            self.after = (None, None)

    def project_boarding(self, validation_id):
        with self.repository.projection_transaction() as transaction:
            trip = transaction.lock_trip_for_boarding(validation_id)
            if trip is None:
                return
            trip_id = trip["trip_id"]
            progress = transaction.progress(trip_id, validation_id)
            if progress["applied"]:
                return
            capacity = capacity_from(trip["payload"])
            transaction.append_boarding(
                trip_id,
                validation_id,
                progress["version"] + 1,
                min(progress["boardings"] + 1, capacity),
                capacity,
                progress["terminal_recorded_at"] or trip["terminal_at"],
            )

    def project_terminals(self, at, limit=32):
        pending = self.repository.pending_terminals(at, limit, self.after_terminal)
        for row in pending:
            try:
                self.project_terminal(row["trip_id"], at)
            except Exception as error:
                logger.warning("Occupancy terminal projection failed (%s)", type(error).__name__)
        self.after_terminal = (
            (pending[-1]["terminal_at"], pending[-1]["trip_id"])
            if len(pending) == limit else (None, None)
        )

    def project_terminal(self, trip_id, at):
        with self.repository.projection_transaction() as transaction:
            trip = transaction.lock_due_trip(trip_id, at)
            if trip is None:
                return
            progress = transaction.progress(trip_id, None)
            if progress["terminal_recorded_at"] is not None:
                return
            cutoff = trip["terminal_at"].astimezone(timezone.utc)
            latest = progress["observed_at"]
            transaction.append_terminal(
                trip_id,
                progress["version"] + 1,
                max(cutoff, latest.astimezone(timezone.utc)) if latest else cutoff,
                capacity_from(trip["payload"]),
            )
