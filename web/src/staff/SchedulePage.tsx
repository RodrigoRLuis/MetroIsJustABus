import { useCallback } from "react";
import { ClockTimeText, Link, Loading } from "../consultation/shared";
import { scheduleClockTime } from "../format/time";
import { useI18n } from "../i18n";
import { ScheduleStatusLabel, scheduleDays } from "./SchedulesPage";
import {
  ConfirmAction,
  StaffReadError,
  useStaff,
  useStaffResource,
  useStaffWrite,
  WriteFeedback,
} from "./shared";

/**
 * One schedule with its template trips and the stop times core computed from the line's current
 * stops; publish a draft, withdraw a draft or a published schedule (FR-NET-03, FR-NET-04).
 */
export function SchedulePage({ scheduleId }: { scheduleId: string }) {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const schedule = useStaffResource(
    useCallback((tk: string) => admin.getSchedule(tk, scheduleId), [admin, scheduleId])
  );
  const stops = useStaffResource(useCallback((tk: string) => admin.listStops(tk), [admin]));
  const lines = useStaffResource(useCallback((tk: string) => admin.listLines(tk), [admin]));
  const { busy, feedback, run } = useStaffWrite();

  const stopName = (stopId: string) =>
    stops.data?.find((s) => s.stop_id === stopId)?.name ??
    (stops.error ? t("consult.stopNameUnavailable") : t("consult.loading"));

  if (schedule.error) {
    return (
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("staff.schedule.title")}</h2>
        <StaffReadError error={schedule.error} onRetry={schedule.reload} />
        <Link to="/staff/schedules">{t("staff.schedule.back")}</Link>
      </section>
    );
  }
  if (!schedule.data) {
    return <Loading />;
  }

  const data = schedule.data;
  const line = lines.data?.find((l) => l.line_id === data.line_id);
  // Every template trip is computed from the same line sequence, so the first one names the columns.
  const columns = [...(data.trips[0]?.stop_times ?? [])].sort((a, b) => a.sequence - b.sequence);
  const trips = [...data.trips].sort((a, b) => a.departure.localeCompare(b.departure));

  return (
    <section className="card" aria-labelledby="page-heading">
      <h2 id="page-heading">
        {data.name} <ScheduleStatusLabel status={data.status} />
      </h2>
      <Link to="/staff/schedules">{t("staff.schedule.back")}</Link>
      <WriteFeedback feedback={feedback} />
      <dl className="profile-list">
        <dt>{t("staff.schedules.line")}</dt>
        <dd>{line ? `${line.code} ${line.name}` : data.line_id}</dd>
        <dt>{t("staff.schedules.days")}</dt>
        <dd>{scheduleDays(data, t)}</dd>
        <dt>{t("staff.schedule.window")}</dt>
        <dd>
          {data.valid_from} – {data.valid_to}
        </dd>
        <dt>{t("staff.schedules.priority")}</dt>
        <dd>{data.priority}</dd>
      </dl>

      <div className="btn-row">
        {data.status === "draft" && (
          <ConfirmAction
            label={t("staff.schedule.publish")}
            question={t("staff.schedule.publishQuestion")}
            confirmLabel={t("staff.schedule.publish")}
            busy={busy}
            onConfirm={() =>
              void run(() => admin.publishSchedule(token, scheduleId), {
                write: "change",
                done: "staff.schedule.published",
                reload: schedule.reload,
              })
            }
          />
        )}
        {data.status !== "withdrawn" && (
          <ConfirmAction
            label={t(data.status === "draft" ? "staff.schedule.discard" : "staff.schedule.withdraw")}
            question={t(
              data.status === "draft"
                ? "staff.schedule.discardQuestion"
                : "staff.schedule.withdrawQuestion"
            )}
            confirmLabel={t(
              data.status === "draft" ? "staff.schedule.discard" : "staff.schedule.withdraw"
            )}
            danger
            busy={busy}
            onConfirm={() =>
              void run(() => admin.withdrawSchedule(token, scheduleId), {
                write: "change",
                done: "staff.schedule.withdrawn",
                reload: schedule.reload,
              })
            }
          />
        )}
      </div>
      {busy && <p role="status">{t("staff.sending")}</p>}

      <h3>{t("staff.schedules.trips")}</h3>
      {trips.length === 0 ? (
        <p>{t("staff.schedule.noTrips")}</p>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label={t("staff.schedules.trips")}>
          <table className="timetable">
            <thead>
              <tr>
                <th scope="col">{t("staff.schedules.departure")}</th>
                <th scope="col">{t("staff.schedules.capacity")}</th>
                {columns.map((c) => (
                  <th scope="col" key={c.sequence}>
                    {stopName(c.stop_id)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {trips.map((trip) => {
                const times = new Map(trip.stop_times.map((s) => [s.sequence, s.local_time]));
                return (
                  <tr key={trip.schedule_trip_id}>
                    <th scope="row">{trip.departure}</th>
                    <td>{trip.capacity}</td>
                    {columns.map((c) => {
                      const time = times.get(c.sequence);
                      return (
                        <td key={c.sequence}>
                          {time ? <ClockTimeText value={scheduleClockTime(time)} /> : "—"}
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
    </section>
  );
}
