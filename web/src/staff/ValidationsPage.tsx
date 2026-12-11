import { useCallback, useState, type FormEvent } from "react";
import type { Validation, ValidationFilter } from "../api/ticketingAdmin";
import { Loading, useConsultation } from "../consultation/shared";
import { formatLisbonDateTime, lisbonDate } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { UUID } from "./rules";
import { periodBounds, PeriodFields, type PeriodDraft } from "../shell/Period";
import {
  LoadMore,
  type Paged,
  StaffReadError,
  StaffTitle,
  StatGrid,
  TableScroll,
  useStaff,
  useStaffPages,
  useStaffResource,
} from "./shared";

/** A page of the history with the totals of the whole selection. */
interface HistoryPage extends Paged<Validation> {
  accepted: number;
  rejected: number;
}

/** Validation activity with filters and totals (FR-VAL-09). */
export function ValidationsPage() {
  const { t, locale } = useI18n();
  const { admin, ticketing } = useStaff();
  const { nowSeconds } = useConsultation();
  const today = lisbonDate(new Date(nowSeconds() * 1000));
  const lines = useStaffResource(useCallback((tk: string) => admin.listLines(tk), [admin]));
  const stops = useStaffResource(useCallback((tk: string) => admin.listStops(tk), [admin]));
  const types = useStaffResource(useCallback(() => ticketing.listPublicTicketTypes(), [ticketing]));
  const [form, setForm] = useState({
    ticketId: "",
    ticketTypeId: "",
    lineId: "",
    tripId: "",
    stopId: "",
  });
  // From today, the end open, by default: either end may be left open, and a day alone is enough (TD-016).
  const [period, setPeriod] = useState<PeriodDraft>({ fromDay: today, fromTime: "", toDay: "", toTime: "" });
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const [filter, setFilter] = useState<ValidationFilter>(() => {
    const range = periodBounds({ fromDay: today, fromTime: "", toDay: "", toTime: "" });
    return "rule" in range ? {} : range;
  });
  const history = useStaffPages<Validation, HistoryPage>(
    useCallback(
      async (tk: string, cursor?: string) => {
        const page = await ticketing.listValidations(tk, filter, cursor);
        return {
          items: page.validations,
          next: page.next_cursor,
          accepted: page.accepted_count,
          rejected: page.rejected_count,
        };
      },
      [ticketing, filter]
    )
  );
  const stopName = (id: string) => stops.data?.find((s) => s.stop_id === id)?.name ?? id;
  const set = (name: keyof typeof form) => (e: { target: { value: string } }) => {
    const value = e.target.value;
    setForm((current) => ({ ...current, [name]: value }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const ticketId = form.ticketId.trim();
    const tripId = form.tripId.trim();
    if ((ticketId && !UUID.test(ticketId)) || (tripId && !UUID.test(tripId))) {
      setRule("staff.rule.ids");
      return;
    }
    const range = periodBounds(period);
    if ("rule" in range) {
      setRule(range.rule);
      return;
    }
    setRule(null);
    setFilter({
      ticketId: ticketId ? ticketId.toLowerCase() : undefined,
      ticketTypeId: form.ticketTypeId || undefined,
      lineId: form.lineId || undefined,
      tripId: tripId ? tripId.toLowerCase() : undefined,
      stopId: form.stopId || undefined,
      ...range,
    });
  };

  const data = history.first.data;
  return (
    <>
      <StaffTitle>{t("staff.validations.title")}</StaffTitle>
      <section className="card" aria-labelledby="page-heading">
        <form className="form-stack form-stack--wide" onSubmit={submit}>
          <PeriodFields value={period} onChange={setPeriod} />
          <div className="filter-row">
            <label className="form-field">
              <span>{t("staff.schedules.line")}</span>
              <select className="form-input" value={form.lineId} onChange={set("lineId")}>
                <option value="">{t("staff.disruptions.anyLine")}</option>
                {(lines.data ?? []).map((line) => (
                  <option key={line.line_id} value={line.line_id}>
                    {line.code} {line.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="form-field">
              <span>{t("staff.validations.stop")}</span>
              <select className="form-input" value={form.stopId} onChange={set("stopId")}>
                <option value="">{t("staff.validations.anyStop")}</option>
                {(stops.data ?? []).map((stop) => (
                  <option key={stop.stop_id} value={stop.stop_id}>
                    {stop.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="form-field">
              <span>{t("staff.tickets.type")}</span>
              <select className="form-input" value={form.ticketTypeId} onChange={set("ticketTypeId")}>
                <option value="">{t("staff.tickets.anyType")}</option>
                {(types.data ?? []).map((type) => (
                  <option key={type.ticket_type_id} value={type.ticket_type_id}>
                    {type.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="filter-row">
            <label className="form-field">
              <span>{t("staff.tickets.ticketId")}</span>
              <input className="form-input" value={form.ticketId} onChange={set("ticketId")} />
            </label>
            <label className="form-field">
              <span>{t("staff.validations.tripId")}</span>
              <input className="form-input" value={form.tripId} onChange={set("tripId")} />
            </label>
          </div>
          {rule && (
            <p className="feedback-error" role="alert">
              {t(rule)}
            </p>
          )}
          <div className="btn-row btn-row--end">
            <button type="submit" className="btn-primary">
              {t("staff.validations.apply")}
            </button>
          </div>
        </form>

        {history.first.error ? (
          <StaffReadError error={history.first.error} onRetry={history.first.reload} />
        ) : history.first.loading || !data ? (
          <Loading />
        ) : (
          <>
            <StatGrid
              live
              testId="validation-totals"
              items={[
                [t("staff.activity.total"), data.accepted + data.rejected],
                [t("staff.validations.accepted"), data.accepted],
                [t("staff.validations.rejected"), data.rejected],
              ]}
            />
            {history.items.length === 0 ? (
              <p>{t("staff.validations.none")}</p>
            ) : (
              <TableScroll label={t("staff.validations.tableLabel")}>
                <table className="data-table staff-table">
                  <thead>
                    <tr>
                      <th scope="col">{t("staff.col.when")}</th>
                      <th scope="col">{t("staff.col.decision")}</th>
                      <th scope="col">{t("staff.validations.stop")}</th>
                      <th scope="col">{t("staff.validations.reason")}</th>
                      <th scope="col">{t("staff.tickets.ticketId")}</th>
                      <th scope="col">{t("staff.validations.tripId")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.items.map((v) => (
                      <tr key={v.validation_id} data-testid="staff-validation">
                        <th scope="row" className="staff-table__nowrap">
                          {formatLisbonDateTime(v.validated_at, locale)}
                        </th>
                        <td className="staff-table__status">
                          <span className={`status-tag status-tag--${v.decision}`}>
                            {t(
                              v.decision === "accepted" ? "staff.validations.acceptedOne" : "staff.validations.rejectedOne"
                            )}
                          </span>
                        </td>
                        <td>
                          <span className="staff-table__text">{stopName(v.stop_id)}</span>
                        </td>
                        <td className="staff-table__nowrap" data-label={t("staff.validations.reason")}>
                          {v.reason_code ?? "—"}
                        </td>
                        <td className="staff-table__id staff-table__id--wrap" data-label={t("staff.tickets.ticketId")}>
                          {v.ticket_id}
                        </td>
                        <td className="staff-table__id staff-table__id--wrap" data-label={t("staff.validations.tripId")}>
                          {v.trip_id}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableScroll>
            )}
            <LoadMore
              next={history.next}
              loading={history.loadingMore}
              error={history.moreError}
              onLoad={() => void history.loadMore()}
            />
          </>
        )}
      </section>
    </>
  );
}
