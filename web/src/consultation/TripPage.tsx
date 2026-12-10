import { useCallback } from "react";
import { instant, type Trip } from "../api/coreNetwork";
import type { TicketingClient } from "../api/ticketing";
import { useResource } from "../api/useResource";
import { lisbonClockTime } from "../format/time";
import { useI18n } from "../i18n";
import {
  affecting,
  ClockTimeText,
  DisruptionBadge,
  DisruptionsUnavailable,
  ErrorNotice,
  Link,
  Loading,
  useConsultation,
  useStopName,
} from "./shared";
import { DisruptionSummary } from "./DisruptionsPage";
import { TripOccupancy } from "./TripOccupancy";
import { FollowControl } from "../notifications/FollowControl";

function delayMinutes(scheduledAt: string, expectedAt: string): number {
  return Math.round((instant(expectedAt) - instant(scheduledAt)) / 60_000);
}

/** Cancelled, withdrawn, delayed or diverted, in words (FR-INF-07). */
export function TripStatus({ trip }: { trip: Pick<Trip, "stops"> & { status: Trip["status"] } }) {
  const { t } = useI18n();
  if (trip.status === "cancelled") {
    return <span className="trip-status trip-status--alert">{t("trip.status.cancelled")}</span>;
  }
  if (trip.status === "withdrawn") {
    return <span className="trip-status trip-status--alert">{t("trip.status.withdrawn")}</span>;
  }
  const delay = Math.max(0, ...trip.stops.map((s) => delayMinutes(s.scheduled_at, s.expected_at)));
  const diverted = trip.stops.some((s) => s.not_served);
  return (
    <>
      {delay > 0 && (
        <span className="trip-status trip-status--warn">
          {t("trip.status.delayed")} {delay} {t("time.minutes")}
        </span>
      )}
      {diverted && (
        <span className="trip-status trip-status--warn">{t("trip.status.diverted")}</span>
      )}
    </>
  );
}

/** One trip with the expected time at each stop (FR-INF-05). */
export function TripPage({ tripId, ticketing }: { tripId: string; ticketing: TicketingClient }) {
  const { t } = useI18n();
  const { network } = useConsultation();

  const trip = useResource(useCallback(() => network.getTrip(tripId), [network, tripId]));
  const lines = useResource(useCallback(() => network.listLines(), [network]));
  const stops = useResource(useCallback(() => network.listStops(), [network]));
  const disruptions = useResource(useCallback(() => network.listDisruptions(), [network]));
  const stopName = useStopName(stops);

  if (trip.error) {
    return (
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("consult.trip")}</h2>
        <ErrorNotice error={trip.error} onRetry={trip.reload} detail />
      </section>
    );
  }
  if (trip.loading || !trip.data) {
    return (
      <section className="card">
        <Loading />
      </section>
    );
  }

  const data = trip.data;
  const line = lines.data?.find((l) => l.line_id === data.line_id);
  const first = data.stops[0];

  return (
    <section className="card" aria-labelledby="page-heading">
      <p>
        <Link to={`/lines/${data.line_id}`}>
          {line ? `${t("consult.line")} ${line.code}` : t("consult.lineDetails")}
        </Link>{" "}
        <DisruptionBadge disruptions={affecting(disruptions.data, "line", data.line_id)} />
      </p>
      {lines.error && <ErrorNotice error={lines.error} onRetry={lines.reload} />}
      {stops.error && <ErrorNotice error={stops.error} onRetry={stops.reload} />}
      <h2 id="page-heading">
        {t("consult.trip")} <ClockTimeText value={lisbonClockTime(first.scheduled_at, data.service_day)} />
        {" · "}
        {data.service_day}
      </h2>
      <p>
        <TripStatus trip={data} />
      </p>
      <TripOccupancy trip={data} ticketing={ticketing} />
      <FollowControl targetType="trip" targetId={data.trip_id} />
      {disruptions.error && <DisruptionsUnavailable onRetry={disruptions.reload} />}
      {affecting(disruptions.data, "trip", data.trip_id).map((d) => (
        <DisruptionSummary key={d.disruption_id} disruption={d} />
      ))}

      <div className="table-scroll" tabIndex={0} role="region" aria-label={t("consult.trip")}>
        <table className="timetable">
          <thead>
            <tr>
              <th scope="col">{t("consult.stop")}</th>
              <th scope="col">{t("consult.scheduled")}</th>
              <th scope="col">{t("consult.expected")}</th>
            </tr>
          </thead>
          <tbody>
            {data.stops.map((stop) => {
              // Cancelled and withdrawn trips show no expected time, so nothing is marked late.
              const late =
                data.status === "scheduled" &&
                delayMinutes(stop.scheduled_at, stop.expected_at) > 0;
              return (
                <tr key={stop.sequence} className={stop.not_served ? "row--not-served" : undefined}>
                  <th scope="row">
                    <Link to={`/stops/${stop.stop_id}`}>{stopName(stop.stop_id)}</Link>{" "}
                    <DisruptionBadge disruptions={affecting(disruptions.data, "stop", stop.stop_id)} />
                    {stop.not_served && (
                      <span className="trip-status trip-status--alert">
                        {t("trip.notServed")}
                        {stop.alternative_stop_id &&
                          ` · ${t("trip.alternativeStop")} ${stopName(stop.alternative_stop_id)}`}
                      </span>
                    )}
                  </th>
                  <td>
                    <ClockTimeText value={lisbonClockTime(stop.scheduled_at, data.service_day)} />
                  </td>
                  <td className={late ? "time--late" : undefined}>
                    {data.status === "scheduled" ? (
                      <ClockTimeText value={lisbonClockTime(stop.expected_at, data.service_day)} />
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
