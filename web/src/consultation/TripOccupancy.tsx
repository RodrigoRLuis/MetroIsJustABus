import { useMemo } from "react";
import { instant, type Trip } from "../api/coreNetwork";
import type { Occupancy, TicketingClient } from "../api/ticketing";
import { useResource } from "../api/useResource";
import { formatLisbonDateTime, lisbonClockTime, lisbonDate } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { useConsultation } from "./shared";

/** From this share of the capacity in use, a trip reads as busy (design TD-004). */
const BUSY_RATIO = 0.7;

export function occupancyLevel(occupancy: Occupancy): TranslationKey {
  if (occupancy.available_capacity <= 0) {
    return "occupancy.level.full";
  }
  return occupancy.occupancy / occupancy.capacity >= BUSY_RATIO
    ? "occupancy.level.busy"
    : "occupancy.level.seats";
}

/**
 * Occupancy of an upcoming or running trip (FR-OCC-05). A finished, cancelled or withdrawn trip
 * reads nothing. A failure leaves the trip's times shown (Invariant 7).
 */
export function TripOccupancy({ trip, ticketing }: { trip: Trip; ticketing: TicketingClient }) {
  const { t, locale } = useI18n();
  const { nowSeconds } = useConsultation();
  const last = trip.stops[trip.stops.length - 1];
  const relevant =
    trip.status === "scheduled" && last !== undefined && instant(last.expected_at) > nowSeconds() * 1000;

  const occupancy = useResource(
    useMemo(
      () => (relevant ? () => ticketing.getOccupancy(trip.trip_id) : null),
      [relevant, ticketing, trip.trip_id]
    )
  );

  if (!relevant) {
    return null;
  }
  if (occupancy.error) {
    return occupancy.error.status === 404 ? (
      <p data-testid="occupancy">{t("occupancy.none")}</p>
    ) : (
      <div className="feedback-error" role="status" data-testid="occupancy">
        <span>{t("occupancy.unavailable")}</span>{" "}
        <button type="button" className="btn-secondary" onClick={occupancy.reload}>
          {t("status.retry")}
        </button>
      </div>
    );
  }
  if (!occupancy.data) {
    return null;
  }
  // With no boardings yet, observed_at is when Ticketing captured the trip, which can be days old,
  // so an observation from another Lisbon day shows its date (TD-004).
  const observed = occupancy.data.observed_at;
  const observedDay = lisbonDate(new Date(observed));
  const today = observedDay === lisbonDate(new Date(nowSeconds() * 1000));
  return (
    <p className="occupancy" data-testid="occupancy">
      <strong>{t("occupancy.label")}:</strong> {t(occupancyLevel(occupancy.data))}
      {" · "}
      {t(today ? "occupancy.observedAt" : "occupancy.observedOn")}{" "}
      <time dateTime={observed}>
        {today ? lisbonClockTime(observed, observedDay).time : formatLisbonDateTime(observed, locale)}
      </time>
    </p>
  );
}
