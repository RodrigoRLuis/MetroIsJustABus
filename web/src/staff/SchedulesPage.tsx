import { useCallback, useId, useState, type FormEvent } from "react";
import type { AdminLine, ScheduleInput, ScheduleStatus, ScheduleSummary } from "../api/coreAdmin";
import { Link, Loading, useConsultation } from "../consultation/shared";
import { lisbonDate } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { scheduleRule } from "./rules";
import {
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

export const WEEKDAYS = [1, 2, 3, 4, 5, 6, 7] as const;

export const WEEKDAY_KEY: Record<number, TranslationKey> = {
  1: "staff.day.1",
  2: "staff.day.2",
  3: "staff.day.3",
  4: "staff.day.4",
  5: "staff.day.5",
  6: "staff.day.6",
  7: "staff.day.7",
};

export const SCHEDULE_STATUS_KEY: Record<ScheduleStatus, TranslationKey> = {
  draft: "staff.schedule.status.draft",
  published: "staff.schedule.status.published",
  withdrawn: "staff.schedule.status.withdrawn",
};

export function ScheduleStatusLabel({ status }: { status: ScheduleStatus }) {
  const { t } = useI18n();
  return <span className={`status-tag status-tag--${status}`}>{t(SCHEDULE_STATUS_KEY[status])}</span>;
}

interface TripRow {
  key: number;
  departure: string;
  capacity: string;
}

let nextTripKey = 1;
const tripRow = (departure = "", capacity = ""): TripRow => ({
  key: nextTripKey++,
  departure,
  capacity,
});

/**
 * A draft with its weekdays, window, priority and template trips (FR-NET-03, FR-NET-04). Departures
 * are Lisbon local times of the service day and are sent as typed (TD-005).
 */
function ScheduleForm({
  lines,
  busy,
  today,
  onSubmit,
}: {
  lines: AdminLine[];
  busy: boolean;
  today: string;
  onSubmit: (input: ScheduleInput) => Promise<boolean>;
}) {
  const { t } = useI18n();
  const active = lines.filter((line) => line.status === "active");
  const [lineId, setLineId] = useState("");
  const [name, setName] = useState("");
  const [days, setDays] = useState<number[]>([1, 2, 3, 4, 5]);
  const [validFrom, setValidFrom] = useState(today);
  const [validTo, setValidTo] = useState("");
  const [priority, setPriority] = useState("0");
  const [trips, setTrips] = useState<TripRow[]>(() => [tripRow()]);
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const windowHint = useId();
  const priorityHint = useId();

  const toggleDay = (day: number) =>
    setDays((current) =>
      current.includes(day) ? current.filter((d) => d !== day) : [...current, day].sort()
    );
  const updateTrip = (key: number, change: Partial<TripRow>) =>
    setTrips((current) => current.map((trip) => (trip.key === key ? { ...trip, ...change } : trip)));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const input: ScheduleInput = {
      line_id: lineId,
      name: name.trim(),
      days_of_week: days,
      valid_from: validFrom,
      valid_to: validTo,
      priority: priority.trim() === "" ? Number.NaN : Number(priority),
      trips: trips.map((trip) => ({
        departure: trip.departure,
        capacity: trip.capacity.trim() === "" ? Number.NaN : Number(trip.capacity),
      })),
    };
    const broken = scheduleRule(input);
    setRule(broken);
    if (!broken) {
      await onSubmit(input);
    }
  };

  return (
    <form className="form-stack form-stack--wide" onSubmit={(e) => void submit(e)}>
      <label className="form-field">
        <span>{t("staff.schedules.line")}</span>
        <select className="form-input" value={lineId} onChange={(e) => setLineId(e.target.value)}>
          <option value="">{t("staff.schedules.chooseLine")}</option>
          {active.map((line) => (
            <option key={line.line_id} value={line.line_id}>
              {line.code} {line.name}
            </option>
          ))}
        </select>
      </label>
      <label className="form-field">
        <span>{t("staff.schedules.name")}</span>
        <input
          className="form-input"
          required
          maxLength={200}
          pattern=".*\S.*"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </label>
      <fieldset className="weekday-picker">
        <legend>{t("staff.schedules.days")}</legend>
        {WEEKDAYS.map((day) => (
          <label key={day} className="form-field--inline">
            <input type="checkbox" checked={days.includes(day)} onChange={() => toggleDay(day)} />{" "}
            {t(WEEKDAY_KEY[day])}
          </label>
        ))}
      </fieldset>
      <label className="form-field">
        <span>{t("staff.schedules.validFrom")}</span>
        <input
          className="form-input"
          type="date"
          required
          value={validFrom}
          onChange={(e) => setValidFrom(e.target.value)}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.schedules.validTo")}</span>
        <input
          className="form-input"
          type="date"
          required
          value={validTo}
          aria-describedby={windowHint}
          onChange={(e) => setValidTo(e.target.value)}
        />
      </label>
      <p id={windowHint} className="form-hint">
        {t("staff.schedules.windowHint")}
      </p>
      <label className="form-field">
        <span>{t("staff.schedules.priority")}</span>
        <input
          className="form-input"
          type="number"
          min={0}
          step={1}
          required
          value={priority}
          aria-describedby={priorityHint}
          onChange={(e) => setPriority(e.target.value)}
        />
      </label>
      <p id={priorityHint} className="form-hint">
        {t("staff.schedules.priorityHint")}
      </p>

      <fieldset className="stop-sequence">
        <legend>{t("staff.schedules.trips")}</legend>
        <p className="form-hint">{t("staff.schedules.tripsHint")}</p>
        <ol className="stop-sequence__list">
          {trips.map((trip, index) => {
            const position = `${t("staff.schedules.trip")} ${index + 1}`;
            return (
              <li key={trip.key} className="stop-sequence__row">
                <label className="form-field">
                  <span>
                    {position}: {t("staff.schedules.departure")}
                  </span>
                  <input
                    className="form-input"
                    type="time"
                    value={trip.departure}
                    onChange={(e) => updateTrip(trip.key, { departure: e.target.value })}
                  />
                </label>
                <label className="form-field">
                  <span>
                    {position}: {t("staff.schedules.capacity")}
                  </span>
                  <input
                    className="form-input"
                    type="number"
                    min={1}
                    step={1}
                    value={trip.capacity}
                    onChange={(e) => updateTrip(trip.key, { capacity: e.target.value })}
                  />
                </label>
                <button
                  type="button"
                  className="btn-secondary"
                  aria-label={`${t("staff.schedules.removeTrip")}: ${position}`}
                  onClick={() => setTrips((current) => current.filter((x) => x.key !== trip.key))}
                >
                  ✕
                </button>
              </li>
            );
          })}
        </ol>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => setTrips((current) => [...current, tripRow()])}
        >
          {t("staff.schedules.addTrip")}
        </button>
      </fieldset>

      {rule && (
        <p className="feedback-error" role="alert">
          {t(rule)}
        </p>
      )}
      <div className="btn-row btn-row--end">
        <button type="submit" className="btn-primary" disabled={busy}>
          {t("staff.schedules.createSubmit")}
        </button>
      </div>
    </form>
  );
}

export function scheduleDays(schedule: ScheduleSummary, t: (key: TranslationKey) => string) {
  return schedule.days_of_week.map((day) => t(WEEKDAY_KEY[day])).join(", ");
}

/** A line's schedules with their status, and new drafts (FR-NET-03, FR-NET-04). */
export function SchedulesPage() {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const { navigate, nowSeconds } = useConsultation();
  const [lineFilter, setLineFilter] = useState("");
  const lines = useStaffResource(useCallback((tk: string) => admin.listLines(tk), [admin]));
  const schedules = useStaffResource(
    useCallback((tk: string) => admin.listSchedules(tk, lineFilter || undefined), [admin, lineFilter])
  );
  const { busy, feedback, run } = useStaffWrite();
  const today = lisbonDate(new Date(nowSeconds() * 1000));

  const lineLabel = (lineId: string) => {
    const line = lines.data?.find((l) => l.line_id === lineId);
    return line ? `${line.code} ${line.name}` : lineId;
  };

  // Searched in the browser; the form stays under the top bar (redesign-web-shell TD-014).
  const scheduleSearch = useListSearch(schedules.data, (schedule) => `${schedule.name} ${lineLabel(schedule.line_id)}`, t("staff.schedules.search"));
  const { visible: shownSchedules, more: shownSchedulesMore, listRef: shownSchedulesRef } = useShowMore(
    scheduleSearch.results,
    scheduleSearch.query
  );

  return (
    <>
      <StaffTitle>{t("staff.schedules.title")}</StaffTitle>
      <section className="card" aria-labelledby="schedule-create-heading">
        <h3 id="schedule-create-heading">{t("staff.schedules.create")}</h3>
        <WriteFeedback feedback={feedback} />
        {lines.error ? (
          <StaffReadError error={lines.error} onRetry={lines.reload} />
        ) : !lines.data ? (
          <Loading />
        ) : (
          <ScheduleForm
            lines={lines.data}
            busy={busy}
            today={today}
            onSubmit={(input) =>
              run(() => admin.createSchedule(token, input), {
                write: "create",
                done: "staff.schedules.created",
                reload: schedules.reload,
                onSuccess: (created) => navigate(`/staff/schedules/${created.schedule_id}`),
              })
            }
          />
        )}
      </section>

      <section className="card" aria-labelledby="schedule-list-heading">
        <h3 id="schedule-list-heading">{t("staff.schedules.listTitle")}</h3>
        <label className="form-field form-field--filter">
          <span>{t("staff.schedules.filterLine")}</span>
          <select
            className="form-input"
            value={lineFilter}
            onChange={(e) => setLineFilter(e.target.value)}
          >
            <option value="">{t("staff.schedules.allLines")}</option>
            {(lines.data ?? []).map((line) => (
              <option key={line.line_id} value={line.line_id}>
                {line.code} {line.name}
              </option>
            ))}
          </select>
        </label>
        {scheduleSearch.form}
        {schedules.error ? (
          <StaffReadError error={schedules.error} onRetry={schedules.reload} />
        ) : schedules.loading || !schedules.data ? (
          <Loading />
        ) : schedules.data.length === 0 ? (
          <p>{t("staff.schedules.none")}</p>
        ) : shownSchedules.length === 0 ? (
          scheduleSearch.noMatch
        ) : (
          <>
            <TableScroll>
              <table className="data-table staff-table">
                <thead>
                  <tr>
                    <th scope="col">{t("staff.col.schedule")}</th>
                    <th scope="col">{t("staff.schedules.line")}</th>
                    <th scope="col">{t("staff.col.validity")}</th>
                    <th scope="col">{t("staff.col.days")}</th>
                    <th scope="col">{t("staff.schedules.priority")}</th>
                    <th scope="col">{t("staff.col.status")}</th>
                  </tr>
                </thead>
                <tbody ref={shownSchedulesRef}>
                  {shownSchedules.map((schedule) => (
                    <tr key={schedule.schedule_id} data-testid="staff-schedule">
                      <th scope="row">
                        <span className="staff-table__clamp" title={schedule.name}>
                          <Link to={`/staff/schedules/${schedule.schedule_id}`}>{schedule.name}</Link>
                        </span>
                      </th>
                      <td>
                        <span className="staff-table__clamp" title={lineLabel(schedule.line_id)}>
                          {lineLabel(schedule.line_id)}
                        </span>
                      </td>
                      <td className="staff-table__nowrap">
                        {schedule.valid_from} – {schedule.valid_to}
                      </td>
                      <td>
                        <span className="staff-table__clamp">{scheduleDays(schedule, t)}</span>
                      </td>
                      <td data-label={t("staff.schedules.priority")}>{schedule.priority}</td>
                      <td>
                        <ScheduleStatusLabel status={schedule.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
            {shownSchedulesMore}
          </>
        )}
      </section>
    </>
  );
}
