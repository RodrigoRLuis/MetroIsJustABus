import { useCallback, useMemo, useState, type FormEvent } from "react";
import type { Trip } from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import { disruptionTypeLabel, ErrorNotice, Link, Loading, useConsultation } from "../consultation/shared";
import { lisbonDate, lisbonDayRange } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { DisruptionStatusLabel, DisruptionWindow } from "./DisruptionsPage";
import { MAX_ACTIVITY_DAYS, periodRule } from "./rules";
import { StaffReadError, useStaff, useStaffResource } from "./shared";

interface Period {
  first: string;
  last: string;
  from: string;
  until: string;
  lineId?: string;
}

const TRIP_STATUSES: Trip["status"][] = ["scheduled", "cancelled", "withdrawn"];
const TRIP_STATUS_KEY: Record<Trip["status"], TranslationKey> = {
  scheduled: "staff.trips.status.scheduled",
  cancelled: "staff.trips.status.cancelled",
  withdrawn: "staff.trips.status.withdrawn",
};

/** The first page of disruptions is enough for a summary; the list screen pages the rest. */
const DISRUPTION_LIMIT = 100;

function TripSection({ period }: { period: Period }) {
  const { t } = useI18n();
  const { network } = useConsultation();
  const trips = useResource(
    useMemo(
      () => () => network.listTripsInRange({ lineId: period.lineId, from: period.first, to: period.last }),
      [network, period]
    )
  );
  return (
    <section className="card" aria-label={t("staff.activity.trips")}>
      <h3>{t("staff.activity.trips")}</h3>
      {trips.error ? (
        <ErrorNotice error={trips.error} onRetry={trips.reload} />
      ) : trips.loading || !trips.data ? (
        <Loading />
      ) : (
        <>
          <ul className="item-list" data-testid="activity-trips">
            <li>
              {t("staff.activity.total")}: {trips.data.trips.length}
            </li>
            {TRIP_STATUSES.map((status) => (
              <li key={status}>
                {t(TRIP_STATUS_KEY[status])}: {trips.data!.trips.filter((x) => x.status === status).length}
              </li>
            ))}
          </ul>
          {trips.data.truncated && (
            <p className="feedback-warning" role="status">
              {t("staff.activity.tripsTruncated")}
            </p>
          )}
        </>
      )}
    </section>
  );
}

function DisruptionSection({ period }: { period: Period }) {
  const { t } = useI18n();
  const { admin } = useStaff();
  const disruptions = useStaffResource(
    useCallback(
      (tk: string) =>
        admin.listDisruptions(tk, {
          from: period.from,
          until: period.until,
          lineId: period.lineId,
          limit: DISRUPTION_LIMIT,
        }),
      [admin, period]
    )
  );
  return (
    <section className="card" aria-label={t("staff.activity.disruptions")}>
      <h3>{t("staff.activity.disruptions")}</h3>
      {disruptions.error ? (
        <StaffReadError error={disruptions.error} onRetry={disruptions.reload} />
      ) : disruptions.loading || !disruptions.data ? (
        <Loading />
      ) : disruptions.data.items.length === 0 ? (
        <p>{t("staff.disruptions.none")}</p>
      ) : (
        <>
          <ul className="item-list staff-list">
            {disruptions.data.items.map((d) => (
              <li key={d.disruption_id} data-testid="activity-disruption">
                <Link to={`/staff/disruptions/${d.disruption_id}`}>{disruptionTypeLabel(d.type, t)}</Link>{" "}
                <DisruptionStatusLabel status={d.status} /> <DisruptionWindow disruption={d} />
              </li>
            ))}
          </ul>
          {disruptions.data.next_cursor && (
            <p className="form-hint">{t("staff.activity.moreDisruptions")}</p>
          )}
        </>
      )}
    </section>
  );
}

function ValidationSection({ period }: { period: Period }) {
  const { t } = useI18n();
  const { ticketing } = useStaff();
  // The totals cover every match, whatever the page size, so one validation is enough to read them.
  const totals = useStaffResource(
    useCallback(
      (tk: string) =>
        ticketing.listValidations(tk, {
          from: period.from,
          until: period.until,
          lineId: period.lineId,
          limit: 1,
        }),
      [ticketing, period]
    )
  );
  return (
    <section className="card" aria-label={t("staff.activity.validations")}>
      <h3>{t("staff.activity.validations")}</h3>
      {totals.error ? (
        <StaffReadError error={totals.error} onRetry={totals.reload} />
      ) : totals.loading || !totals.data ? (
        <Loading />
      ) : (
        <p data-testid="activity-validations">
          {t("staff.validations.accepted")}: {totals.data.accepted_count} · {t("staff.validations.rejected")}:{" "}
          {totals.data.rejected_count}
        </p>
      )}
    </section>
  );
}

/**
 * Past activity over a Lisbon date range, combined from each owner's reads (FR-HIS-02, TD-006). Each
 * section loads and fails on its own.
 */
export function ActivityPage() {
  const { t } = useI18n();
  const { admin } = useStaff();
  const { nowSeconds } = useConsultation();
  const today = lisbonDate(new Date(nowSeconds() * 1000));
  // The last seven days, today included.
  const weekAgo = new Date(Date.parse(`${today}T00:00:00Z`) - 6 * 86_400_000).toISOString().slice(0, 10);
  const lines = useStaffResource(useCallback((tk: string) => admin.listLines(tk), [admin]));
  const [first, setFirst] = useState(weekAgo);
  const [last, setLast] = useState(today);
  const [lineId, setLineId] = useState("");
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const [period, setPeriod] = useState<Period | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const broken = periodRule(first, last, MAX_ACTIVITY_DAYS);
    const range = broken ? null : lisbonDayRange(first, last);
    setRule(broken);
    if (range) {
      setPeriod({ first, last, ...range, lineId: lineId || undefined });
    }
  };

  return (
    <>
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("staff.activity.title")}</h2>
        <p>{t("staff.activity.description")}</p>
        <form className="form-stack form-stack--wide" onSubmit={submit}>
          <div className="filter-row">
            <label className="form-field">
              <span>{t("staff.validations.from")}</span>
              <input className="form-input" type="date" value={first} onChange={(e) => setFirst(e.target.value)} />
            </label>
            <label className="form-field">
              <span>{t("staff.validations.to")}</span>
              <input className="form-input" type="date" value={last} onChange={(e) => setLast(e.target.value)} />
            </label>
            <label className="form-field">
              <span>{t("staff.schedules.line")}</span>
              <select className="form-input" value={lineId} onChange={(e) => setLineId(e.target.value)}>
                <option value="">{t("staff.disruptions.anyLine")}</option>
                {(lines.data ?? []).map((line) => (
                  <option key={line.line_id} value={line.line_id}>
                    {line.code} {line.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {rule && (
            <p className="feedback-error" role="alert">
              {t(rule)}
            </p>
          )}
          <button type="submit" className="btn-primary">
            {t("staff.activity.show")}
          </button>
        </form>
      </section>
      {period && (
        <>
          <TripSection period={period} />
          <DisruptionSection period={period} />
          <ValidationSection period={period} />
        </>
      )}
    </>
  );
}
