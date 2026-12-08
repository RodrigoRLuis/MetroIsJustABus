import logging

from ticketing.backfill import DependencyUnavailable
from ticketing.trip_read_model import InvalidTripSnapshot, read_model_row

logger = logging.getLogger(__name__)


def capacity_from(payload):
    capacity = payload.get("capacity") if isinstance(payload, dict) else None
    if type(capacity) is not int or capacity < 1:
        raise DependencyUnavailable("Trip capacity is unavailable")
    return capacity


class OccupancyService:
    def __init__(self, repository, backfill):
        self.repository = repository
        self.backfill = backfill

    def _trip(self, trip_id, correlation_id):
        trip = self.repository.trip(trip_id)
        if trip is not None:
            return trip
        if self.backfill is None:
            raise DependencyUnavailable("Core backfill is unavailable")
        try:
            snapshot = read_model_row(self.backfill.get_trip(str(trip_id), correlation_id))
        except InvalidTripSnapshot as error:
            raise DependencyUnavailable("Core returned an invalid trip snapshot") from error
        if snapshot.trip_id != str(trip_id):
            raise DependencyUnavailable("Core returned a different trip")
        return self.repository.retain_trip(snapshot)

    def current(self, trip_id, correlation_id):
        trip = self._trip(trip_id, correlation_id)
        capacity = capacity_from(trip["payload"])
        estimate = self.repository.projected_boardings(trip_id)
        observed_at = estimate["observed_at"] or trip["source_occurred_at"]
        return {
            "observed_at": max(observed_at, trip["source_occurred_at"]),
            "capacity": capacity,
            "occupancy": min(estimate["boardings"], capacity),
        }

    def history(self, trip_id, start, end, correlation_id):
        self._trip(trip_id, correlation_id)
        return self.repository.history(trip_id, start, end)


class OccupancyProjector:
    def __init__(self, repository):
        self.repository = repository
        self.after = (None, None)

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
            )
