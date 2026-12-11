import {
  Fragment,
  useCallback,
  useId,
  useMemo,
  useState,
  type FormEvent,
} from "react";
import { instant, type Trip } from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import {
  ClockTimeText,
  ErrorNotice,
  Loading,
  useConsultation,
} from "../consultation/shared";
import { lisbonClockTime, lisbonDate } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import {
  RowFeedback,
  StaffReadError,
  StaffTitle,
  TableScroll,
  useStaff,
  useStaffResource,
  useStaffWrite,
  WriteFeedback,
} from "./shared";
import { useListSearch } from "../shell/ListSearch";
import { useShowMore } from "../shell/ShowMore";

const TRIP_STATUS_KEY: Record<Trip["status"], TranslationKey> = {
  scheduled: "staff.trips.status.scheduled",
  cancelled: "staff.trips.status.cancelled",
  withdrawn: "staff.trips.status.withdrawn",
};

/** Core's rule: only a scheduled trip whose first stop is expected after now (TD-005). */
export function capacityChangeable(trip: Trip, nowMs: number): boolean {
  const first = trip.stops[0];
  return (
    trip.status === "scheduled" &&
    first !== undefined &&
    instant(first.expected_at) > nowMs
  );
}

/**
 * A trip's capacity cells: the field in the Capacity column and Save at the row's end, one form joined by the form
 * attribute, since a form cannot span table cells (redesign-web-shell TD-017).
 */
function CapacityCells({
  trip,
  busy,
  label,
  onSubmit,
}: {
  trip: Trip;
  busy: boolean;
  label: string;
  onSubmit: (capacity: number) => void;
}) {
  const { t } = useI18n();
  const formId = useId();
  const [value, setValue] = useState(String(trip.capacity));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit(Number(value));
  };
  return (
    <>
      <td data-label={t("staff.schedules.capacity")}>
        <input
          className="form-input staff-table__number"
          form={formId}
          type="number"
          min={1}
          step={1}
          required
          aria-label={label}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </td>
      <td className="staff-table__actions">
        <form id={formId} onSubmit={submit}>
          <button
            type="submit"
            className="btn-primary"
            disabled={busy || Number(value) === trip.capacity}
          >
            {t("staff.trips.saveCapacity")}
          </button>
        </form>
      </td>
    </>
  );
}

/** A line's trips on a service day, with the capacity override for trips to come (FR-OCC-01). */
export function TripsPage() {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const { network, nowSeconds } = useConsultation();
  const lines = useStaffResource(
    useCallback((tk: string) => admin.listLines(tk), [admin]),
  );
  const [lineId, setLineId] = useState("");
  const [day, setDay] = useState(() =>
    lisbonDate(new Date(nowSeconds() * 1000)),
  );
  const trips = useResource(
    useMemo(
      () => (lineId && day ? () => network.listTripsForDay(lineId, day) : null),
      [network, lineId, day],
    ),
  );
  const { busy, feedback, run } = useStaffWrite();
  const nowMs = nowSeconds() * 1000;

  // Searched in the browser; the form stays under the top bar (redesign-web-shell TD-014).
  const tripSearch = useListSearch(
    trips.data,
    (trip) =>
      trip.stops[0]
        ? lisbonClockTime(trip.stops[0].scheduled_at, trip.service_day).time
        : trip.trip_id,
    t("staff.trips.search"),
  );
  const {
    visible: shownTrips,
    more: shownTripsMore,
    listRef: shownTripsRef,
  } = useShowMore(tripSearch.results, tripSearch.query);

  return (
    <>
      <StaffTitle>{t("staff.trips.title")}</StaffTitle>
      <section className="card" aria-labelledby="page-heading">
        <p>{t("staff.trips.description")}</p>
        <div className="filter-row">
          <label className="form-field">
            <span>{t("staff.schedules.line")}</span>
            {lines.error ? (
              <StaffReadError error={lines.error} onRetry={lines.reload} />
            ) : (
              <select
                className="form-input"
                value={lineId}
                onChange={(e) => setLineId(e.target.value)}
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
              required
              value={day}
              onChange={(e) => setDay(e.target.value)}
            />
          </label>
        </div>

        <WriteFeedback feedback={feedback} />

        {lineId && tripSearch.form}
        {!lineId ? (
          <p>{t("staff.trips.chooseLine")}</p>
        ) : trips.error ? (
          <ErrorNotice error={trips.error} onRetry={trips.reload} />
        ) : trips.loading || !trips.data ? (
          <Loading />
        ) : trips.data.length === 0 ? (
          <p>{t("staff.trips.none")}</p>
        ) : shownTrips.length === 0 ? (
          tripSearch.noMatch
        ) : (
          <>
            <TableScroll>
              <table className="data-table staff-table">
                <thead>
                  <tr>
                    <th scope="col">{t("staff.col.departure")}</th>
                    <th scope="col">{t("staff.col.status")}</th>
                    <th scope="col">{t("staff.schedules.capacity")}</th>
                    <th scope="col" className="staff-table__actions">
                      <span className="visually-hidden">
                        {t("staff.col.actions")}
                      </span>
                    </th>
                  </tr>
                </thead>
                <tbody ref={shownTripsRef}>
                  {shownTrips.map((trip) => {
                    const first = trip.stops[0];
                    const departure = first
                      ? lisbonClockTime(first.scheduled_at, trip.service_day)
                      : null;
                    const name = `${t("staff.trips.trip")} ${departure?.time ?? trip.trip_id}`;
                    return (
                      <Fragment key={trip.trip_id}>
                        <tr data-testid="staff-trip">
                          <th scope="row">
                            {departure ? (
                              <ClockTimeText value={departure} />
                            ) : (
                              trip.trip_id
                            )}
                          </th>
                          <td className="staff-table__status">
                            <span
                              className={`status-tag status-tag--${trip.status}`}
                            >
                              {t(TRIP_STATUS_KEY[trip.status])}
                            </span>
                          </td>
                          {capacityChangeable(trip, nowMs) ? (
                            <CapacityCells
                              key={`${trip.trip_id}-${trip.capacity}`}
                              trip={trip}
                              busy={busy}
                              label={`${t("staff.trips.newCapacity")}: ${name}`}
                              onSubmit={(capacity) =>
                                void run(
                                  () =>
                                    admin.overrideCapacity(
                                      token,
                                      trip.trip_id,
                                      capacity,
                                    ),
                                  {
                                    write: "change",
                                    done: "staff.trips.capacityChanged",
                                    reload: trips.reload,
                                    // TRIP_STATE_INVALID: the trip started or was cancelled meanwhile.
                                    reloadWhenRejected: true,
                                    at: trip.trip_id,
                                  },
                                )
                              }
                            />
                          ) : (
                            <>
                              <td data-label={t("staff.schedules.capacity")}>
                                {trip.capacity}
                              </td>
                              <td className="staff-table__actions staff-table__muted">
                                {t("staff.trips.locked")}
                              </td>
                            </>
                          )}
                        </tr>
                        <RowFeedback
                          feedback={feedback}
                          at={trip.trip_id}
                          columns={4}
                        />
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </TableScroll>
            {shownTripsMore}
          </>
        )}
      </section>
    </>
  );
}
