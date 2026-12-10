import { useCallback, useState } from "react";
import {
  instant,
  isProjected,
  type Disruption,
  type Line,
  type ListedTrip,
  type TemplateTrip,
  type Timetable,
} from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import { lisbonClockTime, lisbonDate, scheduleClockTime } from "../format/time";
import { useI18n } from "../i18n";
import {
  affecting,
  affectingAny,
  ClockTimeText,
  DisruptionBadge,
  DisruptionsUnavailable,
  ErrorNotice,
  Link,
  Loading,
  useConsultation,
  useStopName,
} from "./shared";
import { DisruptionSummary, isCurrent } from "./DisruptionsPage";
import { TripStatus } from "./TripPage";
import { FollowControl } from "../notifications/FollowControl";

/** A line's stop sequence, its timetable for a date and the trips running that day (FR-INF-02, 04, 05, 07). */
export function LinePage({ lineId }: { lineId: string }) {
  const { t } = useI18n();
  const { network, nowSeconds } = useConsultation();
  // The service day a passenger means by "today" is the Lisbon date, not the UTC one.
  const [date, setDate] = useState(() => lisbonDate(new Date(nowSeconds() * 1000)));

  const line = useResource(useCallback(() => network.getLine(lineId), [network, lineId]));
  const stops = useResource(useCallback(() => network.listStops(), [network]));
  const disruptions = useResource(useCallback(() => network.listDisruptions(), [network]));
  const timetable = useResource(
    useCallback(() => network.getLineTimetable(lineId, date), [network, lineId, date])
  );
  // Days after core's rolling window of 7 days come as projected trips (TD-006, ADR-015).
  const trips = useResource(
    useCallback(
      () => network.listTripsForDay(lineId, date, { includeProjected: true }),
      [network, lineId, date]
    )
  );
  const stopName = useStopName(stops);

  if (line.error) {
    return (
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("consult.line")}</h2>
        <ErrorNotice error={line.error} onRetry={line.reload} detail />
      </section>
    );
  }
  if (line.loading || !line.data) {
    return (
      <section className="card">
        <Loading />
      </section>
    );
  }

  const data = line.data;
  const orderedStops = [...data.stops].sort((a, b) => a.sequence - b.sequence);

  return (
    <>
      <section className="card" aria-labelledby="page-heading">
        <p>
          <Link to="/lines">{t("consult.backToLines")}</Link>
        </p>
        <h2 id="page-heading">
          <span className="line-code">{data.code}</span> {data.name}
        </h2>
        <DisruptionBadge disruptions={affecting(disruptions.data, "line", data.line_id)} />
        <FollowControl targetType="line" targetId={data.line_id} />
        {disruptions.error && <DisruptionsUnavailable onRetry={disruptions.reload} />}
        {stops.error && <ErrorNotice error={stops.error} onRetry={stops.reload} />}

        <h3>{t("consult.stopSequence")}</h3>
        <ol className="item-list item-list--numbered">
          {orderedStops.map((stop) => (
            <li key={stop.sequence}>
              <Link to={`/stops/${stop.stop_id}`}>{stopName(stop.stop_id)}</Link>{" "}
              <DisruptionBadge disruptions={affecting(disruptions.data, "stop", stop.stop_id)} />
            </li>
          ))}
        </ol>
      </section>

      <section className="card" aria-labelledby="schedule-heading">
        <h3 id="schedule-heading">{t("consult.schedule")}</h3>
        <label className="form-field form-field--inline">
          <span>{t("consult.date")}</span>
          <input
            className="form-input"
            type="date"
            required
            value={date}
            onChange={(e) => e.target.value && setDate(e.target.value)}
          />
        </label>
        {timetable.error ? (
          <ErrorNotice error={timetable.error} onRetry={timetable.reload} />
        ) : timetable.loading || !timetable.data ? (
          <Loading />
        ) : (
          <TimetableView
            timetable={timetable.data}
            stopName={stopName}
            disruptions={disruptions.data}
          />
        )}

        <h3>{t("consult.trips")}</h3>
        {trips.error ? (
          <ErrorNotice error={trips.error} onRetry={trips.reload} />
        ) : trips.loading || !trips.data ? (
          <Loading />
        ) : (
          <TripList
            trips={trips.data}
            disruptions={disruptions.data}
            scheduled={(timetable.data?.trips.length ?? 0) > 0}
          />
        )}
      </section>
    </>
  );
}

/** Minutes after the service day's midnight of a schedule time, which may pass 24:00. */
function scheduleMinutes(localTime: string): number {
  const [hours, minutes] = localTime.split(":").map(Number);
  return hours * 60 + minutes;
}

/** Departure from the first stop; trips without stop times sort last. */
function firstDeparture(trip: TemplateTrip): number {
  const first = [...trip.stop_times].sort((a, b) => a.sequence - b.sequence)[0];
  return first ? scheduleMinutes(first.local_time) : Number.POSITIVE_INFINITY;
}

function TimetableView({
  timetable,
  stopName,
  disruptions,
}: {
  timetable: Timetable;
  stopName: (stopId: string) => string;
  disruptions: Disruption[] | null;
}) {
  const { t } = useI18n();
  // The contract does not order the template trips, so the columns follow departure time.
  const templateTrips = [...timetable.trips].sort((a, b) => firstDeparture(a) - firstDeparture(b));
  // Notices cover the line and date whatever their status; resolved and withdrawn ones no longer apply.
  const notices = timetable.notices.filter(isCurrent);
  // Each template stop time names its stop, so the rows do not depend on the line read agreeing with
  // the timetable (TD-001). Core computes every template trip from one line sequence, so the first
  // stop time found for a sequence names its row; a stop visited twice gets a row per sequence.
  const stopAt = new Map<number, string>();
  for (const stopTime of templateTrips.flatMap((trip) => trip.stop_times)) {
    if (!stopAt.has(stopTime.sequence)) {
      stopAt.set(stopTime.sequence, stopTime.stop_id);
    }
  }
  const rows = [...stopAt].sort(([a], [b]) => a - b);

  return (
    <>
      {notices.length > 0 && (
        <ul className="notice-list" aria-label={t("consult.notices")}>
          {notices.map((notice) => (
            <li key={notice.disruption_id}>
              <DisruptionSummary disruption={notice} />
            </li>
          ))}
        </ul>
      )}
      {timetable.schedule_id === null || templateTrips.length === 0 ? (
        <p>{t("consult.noSchedule")}</p>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label={t("consult.schedule")}>
          <table className="timetable">
            <thead>
              <tr>
                <th scope="col">{t("consult.stop")}</th>
                {templateTrips.map((trip, index) => (
                  <th scope="col" key={trip.schedule_trip_id}>
                    {t("consult.trip")} {index + 1}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(([sequence, stopId]) => {
                return (
                  <tr key={sequence}>
                    <th scope="row">
                      {stopName(stopId)}{" "}
                      <DisruptionBadge disruptions={affecting(disruptions, "stop", stopId)} />
                    </th>
                    {templateTrips.map((trip) => {
                      const stopTime = trip.stop_times.find((st) => st.sequence === sequence);
                      return (
                        <td key={trip.schedule_trip_id}>
                          {stopTime ? <ClockTimeText value={scheduleClockTime(stopTime.local_time)} /> : "—"}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function TripList({
  trips,
  disruptions,
  scheduled,
}: {
  trips: ListedTrip[];
  disruptions: Disruption[] | null;
  /** Whether the schedule has trips on this date; core generates the dated trips ahead (TD-002). */
  scheduled: boolean;
}) {
  const { t } = useI18n();
  if (trips.length === 0) {
    return <p>{scheduled ? t("consult.tripsNotYet") : t("consult.noTrips")}</p>;
  }
  return (
    <ul className="item-list">
      {trips.map((trip) => {
        const first = trip.stops[0];
        const departure = <ClockTimeText value={lisbonClockTime(first.scheduled_at, trip.service_day)} />;
        if (isProjected(trip)) {
          // Not stored yet, so there is no trip page to link to. No disruption can name it, so the
          // ones of its line and stops are shown.
          return (
            <li key={`${trip.schedule_trip_id}:${trip.service_day}`}>
              {departure} <span className="trip-status">{t("consult.planned")}</span>{" "}
              <TripStatus trip={trip} />{" "}
              <DisruptionBadge
                disruptions={affectingAny(disruptions, [
                  ["line", trip.line_id],
                  ...trip.stops.map((stop): ["stop", string] => ["stop", stop.stop_id]),
                ])}
              />
            </li>
          );
        }
        // Labelled and ordered by the planned departure; a later expected time is added beside it,
        // and only for a trip that runs (cancelled and withdrawn trips have no expected times).
        const late =
          trip.status === "scheduled" && instant(first.expected_at) > instant(first.scheduled_at);
        return (
          <li key={trip.trip_id}>
            <Link to={`/trips/${trip.trip_id}`}>{departure}</Link>{" "}
            {late && (
              <span className="trip-status trip-status--warn">
                {t("consult.expected")}{" "}
                <ClockTimeText value={lisbonClockTime(first.expected_at, trip.service_day)} />
              </span>
            )}{" "}
            <TripStatus trip={trip} />{" "}
            <DisruptionBadge disruptions={affecting(disruptions, "trip", trip.trip_id)} />
          </li>
        );
      })}
    </ul>
  );
}
