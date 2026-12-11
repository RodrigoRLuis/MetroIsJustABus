import { useCallback, useId, useMemo, useState, type FormEvent } from "react";
import { toApiError, type ApiError } from "../api/client";
import type { AdminLine, AdminStop, DisruptionInput, DisruptionPreview } from "../api/coreAdmin";
import type { Disruption, DisruptionStatus, Trip } from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import {
  disruptionTypeLabel,
  ErrorNotice,
  Link,
  Loading,
  useConsultation,
} from "../consultation/shared";
import { formatLisbonDateTime, lisbonClockTime, lisbonDate, lisbonLocalToUtc } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { useListSearch } from "../shell/ListSearch";
import { useShowMore } from "../shell/ShowMore";
import { disruptionBody, type DisruptionDraft, MAX_DESCRIPTION } from "./rules";
import {
  LoadMore,
  StaffReadError,
  StaffTitle,
  TableScroll,
  useAuthorityOf,
  useDraftKey,
  useStaff,
  useStaffPages,
  useStaffResource,
  useStaffWrite,
  WriteFeedback,
} from "./shared";

export const DISRUPTION_STATUS_KEY: Record<DisruptionStatus, TranslationKey> = {
  planned: "disruption.status.planned",
  active: "disruption.status.active",
  resolved: "disruption.status.resolved",
  withdrawn: "disruption.status.withdrawn",
};

const STATUSES: DisruptionStatus[] = ["planned", "active", "resolved", "withdrawn"];

export function DisruptionStatusLabel({ status }: { status: DisruptionStatus }) {
  const { t } = useI18n();
  return (
    <span className={`status-tag status-tag--disruption-${status}`}>{t(DISRUPTION_STATUS_KEY[status])}</span>
  );
}

/** The window in Lisbon time; an open end says so. */
export function DisruptionWindow({ disruption }: { disruption: Disruption }) {
  const { t, locale } = useI18n();
  return (
    <>
      {t("disruption.from")} {formatLisbonDateTime(disruption.starts_at, locale)}{" "}
      {disruption.ends_at
        ? `${t("disruption.until")} ${formatLisbonDateTime(disruption.ends_at, locale)}`
        : t("staff.disruptions.openEnded")}
    </>
  );
}

/**
 * Disruptions as a table, each row as tall as the others: its type links to its page (redesign-web-shell TD-017).
 * The staff list shows the lines and the description; Past activity shows only the type, status and window.
 */
export function DisruptionTable({
  disruptions,
  lineCode,
  testId,
  withDescription = false,
}: {
  disruptions: Disruption[];
  lineCode?: (lineId: string) => string;
  testId: string;
  withDescription?: boolean;
}) {
  const { t } = useI18n();
  return (
    <table className="data-table staff-table">
      <thead>
        <tr>
          <th scope="col">{t("staff.disruptions.type")}</th>
          {lineCode && <th scope="col">{t("staff.disruptions.lines")}</th>}
          {withDescription && <th scope="col">{t("staff.col.description")}</th>}
          <th scope="col">{t("staff.disruptions.window")}</th>
          <th scope="col">{t("staff.col.status")}</th>
        </tr>
      </thead>
      <tbody>
        {disruptions.map((d) => (
          <tr key={d.disruption_id} data-testid={testId}>
            <th scope="row" className="staff-table__nowrap">
              <Link to={`/staff/disruptions/${d.disruption_id}`}>{disruptionTypeLabel(d.type, t)}</Link>
            </th>
            {lineCode && (
              <td data-label={t("staff.disruptions.lines")}>
                <span className="staff-table__text">{d.line_ids.map(lineCode).join(", ") || "—"}</span>
              </td>
            )}
            {withDescription && (
              <td>
                <span className="staff-table__clamp" title={d.description}>
                  {d.description}
                </span>
              </td>
            )}
            <td className="staff-table__window">
              <DisruptionWindow disruption={d} />
            </td>
            <td className="staff-table__status">
              <DisruptionStatusLabel status={d.status} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Lines picked by checkbox, active lines only: core rejects a deactivated one. */
function LinePicker({
  legend,
  lines,
  selected,
  onChange,
}: {
  legend: string;
  lines: AdminLine[];
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  return (
    <fieldset className="choice-list">
      <legend>{legend}</legend>
      {lines.map((line) => (
        <label key={line.line_id} className="form-field--inline">
          <input
            type="checkbox"
            checked={selected.includes(line.line_id)}
            onChange={() =>
              onChange(
                selected.includes(line.line_id)
                  ? selected.filter((id) => id !== line.line_id)
                  : [...selected, line.line_id]
              )
            }
          />{" "}
          {line.code} {line.name}
        </label>
      ))}
    </fieldset>
  );
}

/** Trips of one line on one service day, picked one (a delay) or several (a cancellation). */
function TripPicker({
  lines,
  single,
  selected,
  onChange,
  onTripStops,
}: {
  lines: AdminLine[];
  single: boolean;
  selected: string[];
  onChange: (ids: string[]) => void;
  onTripStops?: (stops: Array<{ sequence: number; stop_id: string }>) => void;
}) {
  const { t } = useI18n();
  const { network, nowSeconds } = useConsultation();
  const [lineId, setLineId] = useState("");
  const [day, setDay] = useState(() => lisbonDate(new Date(nowSeconds() * 1000)));
  const trips = useResource(
    useMemo(
      () => (lineId && day ? () => network.listTripsForDay(lineId, day) : null),
      [network, lineId, day]
    )
  );
  const departure = (trip: Trip) =>
    trip.stops[0] ? lisbonClockTime(trip.stops[0].scheduled_at, trip.service_day).time : "";
  // A day of a busy line has tens of trips: searched by departure time, and shown in steps (redesign-web-shell TD-011).
  const search = useListSearch(trips.data, (trip) => departure(trip) || trip.trip_id, t("staff.trips.search"), {
    nested: true,
  });
  const { visible, more, listRef } = useShowMore(search.results, `${lineId} ${day} ${search.query}`);
  const toggle = (tripId: string) => {
    if (single) {
      onChange([tripId]);
      const trip = trips.data?.find((x) => x.trip_id === tripId);
      onTripStops?.(trip ? trip.stops : []);
      return;
    }
    onChange(selected.includes(tripId) ? selected.filter((id) => id !== tripId) : [...selected, tripId]);
  };

  return (
    <fieldset className="choice-list">
      <legend>{single ? t("staff.disruptions.trip") : t("staff.disruptions.trips")}</legend>
      <div className="filter-row">
        <label className="form-field">
          <span>{t("staff.schedules.line")}</span>
          <select className="form-input" value={lineId} onChange={(e) => setLineId(e.target.value)}>
            <option value="">{t("staff.schedules.chooseLine")}</option>
            {lines.map((line) => (
              <option key={line.line_id} value={line.line_id}>
                {line.code} {line.name}
              </option>
            ))}
          </select>
        </label>
        <label className="form-field">
          <span>{t("staff.trips.serviceDay")}</span>
          <input className="form-input" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
        </label>
      </div>
      {!lineId ? null : trips.error ? (
        <ErrorNotice error={trips.error} onRetry={trips.reload} />
      ) : trips.loading || !trips.data ? (
        <Loading />
      ) : trips.data.length === 0 ? (
        <p>{t("staff.trips.none")}</p>
      ) : (
        <>
          {search.form}
          {search.noMatch}
          <div className="choice-list__items" ref={listRef}>
            {visible.map((trip) => (
              <label key={trip.trip_id} className="form-field--inline">
                <input
                  type={single ? "radio" : "checkbox"}
                  name={single ? "delay-trip" : undefined}
                  checked={selected.includes(trip.trip_id)}
                  onChange={() => toggle(trip.trip_id)}
                />{" "}
                {t("staff.trips.trip")} {departure(trip)}
              </label>
            ))}
          </div>
          {more}
        </>
      )}
    </fieldset>
  );
}

/** Stops not served by a diversion, from the chosen lines, each with an optional active alternative. */
function DiversionStops({
  lines,
  stops,
  value,
  onChange,
}: {
  lines: AdminLine[];
  stops: AdminStop[];
  value: DisruptionDraft["stops"];
  onChange: (stops: DisruptionDraft["stops"]) => void;
}) {
  const { t } = useI18n();
  const served = [...new Set(lines.flatMap((line) => line.stops.map((s) => s.stop_id)))];
  const nameOf = (stopId: string) => stops.find((s) => s.stop_id === stopId)?.name ?? stopId;
  const active = stops.filter((s) => s.status === "active");
  if (served.length === 0) {
    return <p className="form-hint">{t("staff.disruptions.chooseLinesFirst")}</p>;
  }
  return (
    <fieldset className="choice-list">
      <legend>{t("staff.disruptions.stopsNotServed")}</legend>
      {served.map((stopId) => {
        const chosen = value.find((s) => s.stop_id === stopId);
        const name = nameOf(stopId);
        return (
          <div key={stopId} className="filter-row">
            <label className="form-field--inline">
              <input
                type="checkbox"
                checked={Boolean(chosen)}
                onChange={() =>
                  onChange(
                    chosen
                      ? value.filter((s) => s.stop_id !== stopId)
                      : [...value, { stop_id: stopId, alternative_stop_id: null }]
                  )
                }
              />{" "}
              {name}
            </label>
            {chosen && (
              <label className="form-field">
                <span>
                  {t("staff.disruptions.alternative")}: {name}
                </span>
                <select
                  className="form-input"
                  value={chosen.alternative_stop_id ?? ""}
                  onChange={(e) =>
                    onChange(
                      value.map((s) =>
                        s.stop_id === stopId ? { ...s, alternative_stop_id: e.target.value || null } : s
                      )
                    )
                  }
                >
                  <option value="">{t("staff.disruptions.noAlternative")}</option>
                  {active
                    .filter((s) => s.stop_id !== stopId)
                    .map((s) => (
                      <option key={s.stop_id} value={s.stop_id}>
                        {s.name}
                      </option>
                    ))}
                </select>
              </label>
            )}
          </div>
        );
      })}
    </fieldset>
  );
}

const emptyDraft = (): DisruptionDraft => ({
  type: "cancellation",
  description: "",
  startsLocal: "",
  endsLocal: "",
  cancelBy: "lines",
  lineIds: [],
  tripIds: [],
  stops: [],
  delayMinutes: "",
  delayFromSequence: "",
});

/**
 * A new disruption: the scope its type allows (TD-005), a window typed in Lisbon time (TD-004), a
 * preview without side effects, and one idempotency key per unchanged draft (TD-002).
 */
function DisruptionForm({
  lines,
  stops,
  busy,
  onRegister,
}: {
  lines: AdminLine[];
  stops: AdminStop[];
  busy: boolean;
  onRegister: (body: DisruptionInput) => void;
}) {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const active = lines.filter((line) => line.status === "active");
  const [draft, setDraft] = useState<DisruptionDraft>(emptyDraft);
  const [tripStops, setTripStops] = useState<Array<{ sequence: number; stop_id: string }>>([]);
  const [rules, setRules] = useState<TranslationKey[]>([]);
  const [preview, setPreview] = useState<DisruptionPreview | null>(null);
  const [previewError, setPreviewError] = useState<ApiError | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const windowHint = useId();
  useAuthorityOf(previewError);

  const change = (patch: Partial<DisruptionDraft>) => {
    setDraft((current) => ({ ...current, ...patch }));
    setPreview(null);
  };
  const checked = () => {
    const result = disruptionBody(draft, lisbonLocalToUtc);
    setRules("rules" in result ? result.rules : []);
    return "body" in result ? result.body : null;
  };
  const nameOf = (stopId: string) => stops.find((s) => s.stop_id === stopId)?.name ?? stopId;

  const runPreview = async () => {
    const body = checked();
    if (!body) {
      return;
    }
    setPreviewing(true);
    setPreviewError(null);
    try {
      setPreview(await admin.previewDisruption(token, body));
    } catch (reason) {
      setPreviewError(toApiError(reason));
    } finally {
      setPreviewing(false);
    }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body = checked();
    if (body) {
      onRegister(body);
    }
  };
  const chosenLines = active.filter((line) => draft.lineIds.includes(line.line_id));

  return (
    <form className="form-stack form-stack--wide" onSubmit={submit}>
      <label className="form-field">
        <span>{t("staff.disruptions.type")}</span>
        <select
          className="form-input"
          value={draft.type}
          onChange={(e) =>
            change({ type: e.target.value as DisruptionDraft["type"], tripIds: [], stops: [] })
          }
        >
          {(["cancellation", "delay", "diversion"] as const).map((type) => (
            <option key={type} value={type}>
              {disruptionTypeLabel(type, t)}
            </option>
          ))}
        </select>
      </label>
      <label className="form-field">
        <span>{t("staff.disruptions.description")}</span>
        <textarea
          className="form-input"
          maxLength={MAX_DESCRIPTION}
          value={draft.description}
          onChange={(e) => change({ description: e.target.value })}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.disruptions.startsAt")}</span>
        <input
          className="form-input"
          type="datetime-local"
          value={draft.startsLocal}
          aria-describedby={windowHint}
          onChange={(e) => change({ startsLocal: e.target.value })}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.disruptions.endsAt")}</span>
        <input
          className="form-input"
          type="datetime-local"
          value={draft.endsLocal}
          aria-describedby={windowHint}
          onChange={(e) => change({ endsLocal: e.target.value })}
        />
      </label>
      <p id={windowHint} className="form-hint">
        {t("staff.disruptions.windowHint")}
      </p>

      {draft.type === "cancellation" && (
        <fieldset className="choice-list">
          <legend>{t("staff.disruptions.cancelBy")}</legend>
          {(["lines", "trips"] as const).map((by) => (
            <label key={by} className="form-field--inline">
              <input
                type="radio"
                name="cancel-by"
                checked={draft.cancelBy === by}
                onChange={() => change({ cancelBy: by, lineIds: [], tripIds: [] })}
              />{" "}
              {t(by === "lines" ? "staff.disruptions.byLines" : "staff.disruptions.byTrips")}
            </label>
          ))}
        </fieldset>
      )}
      {(draft.type === "diversion" || (draft.type === "cancellation" && draft.cancelBy === "lines")) && (
        <LinePicker
          legend={t("staff.disruptions.lines")}
          lines={active}
          selected={draft.lineIds}
          onChange={(lineIds) =>
            change({
              lineIds,
              stops: draft.stops.filter((s) =>
                active.some((l) => lineIds.includes(l.line_id) && l.stops.some((x) => x.stop_id === s.stop_id))
              ),
            })
          }
        />
      )}
      {draft.type === "diversion" && (
        <DiversionStops lines={chosenLines} stops={stops} value={draft.stops} onChange={(s) => change({ stops: s })} />
      )}
      {(draft.type === "delay" || (draft.type === "cancellation" && draft.cancelBy === "trips")) && (
        <TripPicker
          key={draft.type}
          lines={active}
          single={draft.type === "delay"}
          selected={draft.tripIds}
          onChange={(tripIds) => change({ tripIds, delayFromSequence: "" })}
          onTripStops={setTripStops}
        />
      )}
      {draft.type === "delay" && (
        <>
          <label className="form-field">
            <span>{t("staff.disruptions.delayFrom")}</span>
            <select
              className="form-input"
              value={draft.delayFromSequence}
              onChange={(e) => change({ delayFromSequence: e.target.value })}
            >
              <option value="">{t("staff.lines.chooseStop")}</option>
              {tripStops.map((s) => (
                <option key={s.sequence} value={String(s.sequence)}>
                  {s.sequence}. {nameOf(s.stop_id)}
                </option>
              ))}
            </select>
          </label>
          <label className="form-field">
            <span>{t("staff.disruptions.delayMinutes")}</span>
            <input
              className="form-input"
              type="number"
              min={1}
              step={1}
              value={draft.delayMinutes}
              onChange={(e) => change({ delayMinutes: e.target.value })}
            />
          </label>
        </>
      )}

      {rules.length === 1 && (
        <p className="feedback-error" role="alert">
          {t(rules[0])}
        </p>
      )}
      {rules.length > 1 && (
        <div className="feedback-error" role="alert">
          <p>{t("staff.rule.several")}</p>
          <ul className="feedback-list">
            {rules.map((key) => (
              <li key={key}>{t(key)}</li>
            ))}
          </ul>
        </div>
      )}
      {previewError && <StaffReadError error={previewError} onRetry={() => void runPreview()} />}
      {preview && (
        <p role="status" className="feedback-ok">
          {t("staff.disruptions.previewResult")}: {preview.line_ids.length} {t("staff.disruptions.linesCount")},{" "}
          {preview.stop_ids.length} {t("staff.disruptions.stopsCount")}, {preview.trip_ids.length}{" "}
          {t("staff.disruptions.tripsCount")}
        </p>
      )}
      <div className="btn-row btn-row--end">
        <button
          type="button"
          className="btn-secondary"
          disabled={busy || previewing}
          onClick={() => void runPreview()}
        >
          {t("staff.disruptions.preview")}
        </button>
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? t("staff.sending") : t("staff.disruptions.registerSubmit")}
        </button>
      </div>
    </form>
  );
}

/** Disruptions in any status, paged, and new registrations (FR-DIS-01, FR-DIS-02). */
export function DisruptionsPage() {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const [status, setStatus] = useState<DisruptionStatus | "">("");
  const [lineId, setLineId] = useState("");
  const [formKey, setFormKey] = useState(0);
  const lines = useStaffResource(useCallback((tk: string) => admin.listLines(tk), [admin]));
  const stops = useStaffResource(useCallback((tk: string) => admin.listStops(tk), [admin]));
  const list = useStaffPages<Disruption>(
    useCallback(
      async (tk: string, cursor?: string) => {
        const page = await admin.listDisruptions(
          tk,
          { status: status || undefined, lineId: lineId || undefined },
          cursor
        );
        return { items: page.items, next: page.next_cursor };
      },
      [admin, status, lineId]
    )
  );
  const { busy, feedback, run } = useStaffWrite();
  const { keyFor, reset } = useDraftKey();
  const lineCode = (id: string) => lines.data?.find((l) => l.line_id === id)?.code ?? id;

  const register = (body: DisruptionInput) => {
    const key = keyFor(body);
    void run(() => admin.registerDisruption(token, body, key), {
      write: "keyed-create",
      done: "staff.disruptions.registered",
      reload: list.first.reload,
      onSuccess: () => {
        reset();
        setFormKey((n) => n + 1);
      },
    });
  };

  return (
    <>
      <StaffTitle>{t("staff.disruptions.title")}</StaffTitle>
      <section className="card" aria-labelledby="disruption-create-heading">
        <h3 id="disruption-create-heading">{t("staff.disruptions.register")}</h3>
        {lines.error ? (
          <StaffReadError error={lines.error} onRetry={lines.reload} />
        ) : stops.error ? (
          <StaffReadError error={stops.error} onRetry={stops.reload} />
        ) : !lines.data || !stops.data ? (
          <Loading />
        ) : (
          <DisruptionForm
            key={formKey}
            lines={lines.data}
            stops={stops.data}
            busy={busy}
            onRegister={register}
          />
        )}
        <WriteFeedback feedback={feedback} />
      </section>

      <section className="card" aria-labelledby="disruption-list-heading">
        <h3 id="disruption-list-heading">{t("staff.disruptions.listTitle")}</h3>
        <div className="filter-row">
          <label className="form-field">
            <span>{t("staff.disruptions.status")}</span>
            <select
              className="form-input"
              value={status}
              onChange={(e) => setStatus(e.target.value as DisruptionStatus | "")}
            >
              <option value="">{t("staff.disruptions.anyStatus")}</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {t(DISRUPTION_STATUS_KEY[s])}
                </option>
              ))}
            </select>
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
        {list.first.error ? (
          <StaffReadError error={list.first.error} onRetry={list.first.reload} />
        ) : list.first.loading || !list.first.data ? (
          <Loading />
        ) : list.items.length === 0 ? (
          <p>{t("staff.disruptions.none")}</p>
        ) : (
          <TableScroll>
            <DisruptionTable disruptions={list.items} lineCode={lineCode} testId="staff-disruption" withDescription />
          </TableScroll>
        )}
        <LoadMore
          next={list.next}
          loading={list.loadingMore}
          error={list.moreError}
          onLoad={() => void list.loadMore()}
        />
      </section>
    </>
  );
}
