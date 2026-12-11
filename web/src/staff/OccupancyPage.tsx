import { useCallback, useMemo, useState } from "react";
import type { Trip } from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import { ErrorNotice, Loading, useConsultation } from "../consultation/shared";
import { formatLisbonDateTime, lisbonClockTime, lisbonDate } from "../format/time";
import { useI18n } from "../i18n";
import { StaffReadError, StaffTitle, StatGrid, useStaff, useStaffResource } from "./shared";

/** Current occupancy and the recorded observations of one trip (FR-OCC-04). */
function TripOccupancy({ trip, label }: { trip: Trip; label: string }) {
  const { t, locale } = useI18n();
  const { ticketing } = useStaff();
  const current = useStaffResource(
    useCallback(() => ticketing.getOccupancy(trip.trip_id), [ticketing, trip.trip_id])
  );
  const history = useStaffResource(
    useCallback((tk: string) => ticketing.listOccupancyHistory(tk, trip.trip_id), [ticketing, trip.trip_id])
  );

  return (
    <section className="card" aria-label={label}>
      <h3>{label}</h3>
      {current.error ? (
        <StaffReadError error={current.error} onRetry={current.reload} />
      ) : current.loading || !current.data ? (
        <Loading />
      ) : (
        <StatGrid
          testId="current-occupancy"
          items={[
            [t("staff.occupancy.current"), current.data.occupancy],
            [t("staff.schedules.capacity"), current.data.capacity],
            [t("staff.occupancy.available"), current.data.available_capacity],
          ]}
        />
      )}
      <h4>{t("staff.occupancy.history")}</h4>
      {history.error ? (
        <StaffReadError error={history.error} onRetry={history.reload} />
      ) : history.loading || !history.data ? (
        <Loading />
      ) : history.data.length === 0 ? (
        <p>{t("staff.occupancy.noObservations")}</p>
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">{t("staff.occupancy.observedAt")}</th>
              <th scope="col">{t("occupancy.label")}</th>
              <th scope="col">{t("staff.schedules.capacity")}</th>
              <th scope="col">{t("staff.occupancy.available")}</th>
            </tr>
          </thead>
          <tbody>
            {history.data.map((o) => (
              <tr key={o.observed_at} data-testid="occupancy-observation">
                <td>{formatLisbonDateTime(o.observed_at, locale)}</td>
                <td>{o.occupancy}</td>
                <td>{o.capacity}</td>
                <td>{o.available_capacity}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

/** Pick a line, a service day and a trip, then read its occupancy (FR-OCC-04). */
export function OccupancyPage() {
  const { t } = useI18n();
  const { admin } = useStaff();
  const { network, nowSeconds } = useConsultation();
  const lines = useStaffResource(useCallback((tk: string) => admin.listLines(tk), [admin]));
  const [lineId, setLineId] = useState("");
  const [day, setDay] = useState(() => lisbonDate(new Date(nowSeconds() * 1000)));
  const [tripId, setTripId] = useState("");
  const trips = useResource(
    useMemo(
      () => (lineId && day ? () => network.listTripsForDay(lineId, day) : null),
      [network, lineId, day]
    )
  );
  const departure = (trip: Trip) =>
    trip.stops[0] ? lisbonClockTime(trip.stops[0].scheduled_at, trip.service_day).time : trip.trip_id;
  const chosen = trips.data?.find((trip) => trip.trip_id === tripId);

  return (
    <>
      <StaffTitle>{t("staff.occupancy.title")}</StaffTitle>
      <section className="card" aria-labelledby="page-heading">
        {/* What the box is for, at its top, before its fields (redesign-web-shell TD-017). */}
        <p>{t("staff.occupancy.description")}</p>
        <div className="filter-row">
          <label className="form-field">
            <span>{t("staff.schedules.line")}</span>
            {lines.error ? (
              <StaffReadError error={lines.error} onRetry={lines.reload} />
            ) : (
              <select
                className="form-input"
                value={lineId}
                onChange={(e) => {
                  setLineId(e.target.value);
                  setTripId("");
                }}
              >
                <option value="">{t("staff.schedules.chooseLine")}</option>
                {(lines.data ?? []).map((line) => (
                  <option key={line.line_id} value={line.line_id}>
                    {line.code} {line.name}
                  </option>
                ))}
              </select>
            )}
          </label>
          <label className="form-field">
            <span>{t("staff.trips.serviceDay")}</span>
            <input
              className="form-input"
              type="date"
              value={day}
              onChange={(e) => {
                setDay(e.target.value);
                setTripId("");
              }}
            />
          </label>
        </div>
        {!lineId ? null : trips.error ? (
          <ErrorNotice error={trips.error} onRetry={trips.reload} />
        ) : trips.loading || !trips.data ? (
          <Loading />
        ) : trips.data.length === 0 ? (
          <p>{t("staff.trips.none")}</p>
        ) : (
          <label className="form-field">
            <span>{t("staff.disruptions.trip")}</span>
            <select className="form-input" value={tripId} onChange={(e) => setTripId(e.target.value)}>
              <option value="">{t("staff.occupancy.chooseTrip")}</option>
              {trips.data.map((trip) => (
                <option key={trip.trip_id} value={trip.trip_id}>
                  {t("staff.trips.trip")} {departure(trip)}
                </option>
              ))}
            </select>
          </label>
        )}
      </section>
      {chosen && (
        <TripOccupancy
          key={chosen.trip_id}
          trip={chosen}
          label={`${t("staff.trips.trip")} ${departure(chosen)}`}
        />
      )}
    </>
  );
}
