import { useCallback } from "react";
import type { Departure, Line } from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import { lisbonClockTime, lisbonDate } from "../format/time";
import { useI18n } from "../i18n";
import {
  affecting,
  ClockTimeText,
  DisruptionBadge,
  DisruptionsUnavailable,
  ErrorNotice,
  Link,
  Loading,
  stopNames,
  useConsultation,
  useStopName,
} from "./shared";
import { DisruptionSummary } from "./DisruptionsPage";

/** A stop, the lines serving it and its next departures across all lines (FR-INF-03, FR-INF-06). */
export function StopPage({ stopId }: { stopId: string }) {
  const { t } = useI18n();
  const { network } = useConsultation();

  const stop = useResource(useCallback(() => network.getStop(stopId), [network, stopId]));
  const lines = useResource(useCallback(() => network.listLines(), [network]));
  const stops = useResource(useCallback(() => network.listStops(), [network]));
  const departures = useResource(
    useCallback(() => network.listStopDepartures(stopId), [network, stopId])
  );
  const disruptions = useResource(useCallback(() => network.listDisruptions(), [network]));
  const stopName = useStopName(stopNames(stops.data));

  if (stop.error) {
    return (
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("consult.stop")}</h2>
        <ErrorNotice error={stop.error} onRetry={stop.reload} />
      </section>
    );
  }
  if (stop.loading || !stop.data) {
    return (
      <section className="card">
        <Loading />
      </section>
    );
  }

  const data = stop.data;
  const lineById = new Map((lines.data ?? []).map((l) => [l.line_id, l]));
  const serving = data.line_ids
    .map((id) => lineById.get(id))
    .filter((l): l is Line => l !== undefined)
    .sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true }));

  return (
    <>
      <section className="card" aria-labelledby="page-heading">
        <p>
          <Link to="/lines">{t("consult.backToLines")}</Link>
        </p>
        <h2 id="page-heading">{data.name}</h2>
        {disruptions.error && <DisruptionsUnavailable onRetry={disruptions.reload} />}
        {affecting(disruptions.data, "stop", data.stop_id).map((d) => (
          <DisruptionSummary key={d.disruption_id} disruption={d} />
        ))}

        <h3>{t("consult.servingLines")}</h3>
        {lines.error ? (
          <ErrorNotice error={lines.error} onRetry={lines.reload} />
        ) : (
          <ul className="item-list">
            {serving.map((line) => (
              <li key={line.line_id}>
                <Link to={`/lines/${line.line_id}`}>
                  <strong className="line-code">{line.code}</strong> {line.name}
                </Link>{" "}
                <DisruptionBadge disruptions={affecting(disruptions.data, "line", line.line_id)} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card" aria-labelledby="departures-heading">
        <h3 id="departures-heading">{t("consult.nextDepartures")}</h3>
        <button type="button" className="btn-secondary" onClick={departures.reload}>
          {t("consult.refresh")}
        </button>
        {departures.error ? (
          <ErrorNotice error={departures.error} onRetry={departures.reload} />
        ) : departures.loading || !departures.data ? (
          <Loading />
        ) : departures.data.items.length === 0 ? (
          <p>{t("consult.noDepartures")}</p>
        ) : (
          <ul className="item-list">
            {departures.data.items.map((departure) => (
              <DepartureItem
                key={`${departure.trip_id}-${departure.sequence}`}
                departure={departure}
                line={lineById.get(departure.line_id)}
                stopName={stopName}
                tripDisrupted={affecting(disruptions.data, "trip", departure.trip_id)}
              />
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function DepartureItem({
  departure,
  line,
  stopName,
  tripDisrupted,
}: {
  departure: Departure;
  line: Line | undefined;
  stopName: (stopId: string) => string;
  tripDisrupted: ReturnType<typeof affecting>;
}) {
  const { t } = useI18n();
  // Departures carry no service day; the scheduled instant's Lisbon date anchors the next-day marker.
  const serviceDay = lisbonDate(new Date(departure.scheduled_at));
  const expected = lisbonClockTime(departure.expected_at, serviceDay);
  const scheduled = lisbonClockTime(departure.scheduled_at, serviceDay);
  const late = departure.expected_at > departure.scheduled_at;

  return (
    <li>
      <Link to={`/trips/${departure.trip_id}`}>
        <strong className="line-code">{line?.code ?? "?"}</strong>{" "}
        <ClockTimeText value={departure.status === "cancelled" ? scheduled : expected} />
      </Link>{" "}
      {departure.status === "cancelled" ? (
        <span className="trip-status trip-status--alert">{t("trip.status.cancelled")}</span>
      ) : (
        late && (
          <span className="trip-status trip-status--warn">
            {t("consult.scheduled")} <ClockTimeText value={scheduled} />
          </span>
        )
      )}
      {departure.not_served && (
        <span className="trip-status trip-status--alert">
          {t("trip.notServed")}
          {departure.alternative_stop_id &&
            ` · ${t("trip.alternativeStop")} ${stopName(departure.alternative_stop_id)}`}
        </span>
      )}{" "}
      <DisruptionBadge disruptions={tripDisrupted} />
    </li>
  );
}
