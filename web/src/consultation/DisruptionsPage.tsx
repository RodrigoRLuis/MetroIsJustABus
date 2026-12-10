import { useCallback, useState, type FormEvent } from "react";
import { instant, type Disruption, type DisruptionStatus } from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import { formatLisbonDateTime, lisbonLocalToUtc, nextDay } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { disruptionTypeLabel, ErrorNotice, Loading, useConsultation } from "./shared";
import { matchesQuery } from "../shell/ListSearch";
import { useShowMore } from "../shell/ShowMore";

const STATUS_KEY: Record<DisruptionStatus, TranslationKey> = {
  active: "disruption.status.active",
  planned: "disruption.status.planned",
  resolved: "disruption.status.resolved",
  withdrawn: "disruption.status.withdrawn",
};

/**
 * True when the disruption starts within the period (UTC instants, either end open): from that moment forward
 * and no later than its end (redesign-web-shell TD-016).
 */
export function startsWithin(disruption: Disruption, from: string | null, to: string | null): boolean {
  const start = instant(disruption.starts_at);
  return (from === null || start >= instant(from)) && (to === null || start <= instant(to));
}

/**
 * The period's ends as UTC instants, from Lisbon days and optional times (TD-016). A day alone is enough: From
 * starts at its 00:00 and To ends with its last moment, so "To 11 December" includes all of the 11th. An empty
 * day leaves that end open; a time without its day is ignored.
 */
export function periodInstants(
  fromDay: string,
  fromTime: string,
  toDay: string,
  toTime: string
): { fromAt: string | null; toAt: string | null } {
  const fromAt = fromDay ? lisbonLocalToUtc(`${fromDay}T${fromTime || "00:00"}`) : null;
  let toAt: string | null = null;
  if (toDay && toTime) {
    toAt = lisbonLocalToUtc(`${toDay}T${toTime}`);
  } else if (toDay) {
    const nextMidnight = lisbonLocalToUtc(`${nextDay(toDay)}T00:00`);
    toAt = nextMidnight ? new Date(instant(nextMidnight) - 1).toISOString() : null;
  }
  return { fromAt, toAt };
}

interface DisruptionSearch {
  words: string;
  fromDay: string;
  fromTime: string;
  toDay: string;
  toTime: string;
}

const EMPTY_SEARCH: DisruptionSearch = { words: "", fromDay: "", fromTime: "", toDay: "", toTime: "" };

/** Active and planned disruptions are current; resolved and withdrawn ones are history. */
export function isCurrent(disruption: Disruption): boolean {
  return disruption.status === "active" || disruption.status === "planned";
}

/** One disruption, highlighted, with its window in Lisbon time (FR-INF-07, NFR-USA-02). */
export function DisruptionSummary({ disruption }: { disruption: Disruption }) {
  const { t, locale } = useI18n();
  const active = disruption.status === "active";
  return (
    <div
      className={`disruption-card ${active ? "disruption-card--active" : "disruption-card--planned"}`}
      data-testid="disruption-summary"
    >
      <p className="disruption-card__title">
        <strong>
          {disruptionTypeLabel(disruption.type, t)}
          {disruption.type === "delay" && disruption.delay_minutes
            ? ` (+${disruption.delay_minutes} ${t("time.minutes")})`
            : ""}
        </strong>
        {" · "}
        {t(STATUS_KEY[disruption.status])}
      </p>
      <p>{disruption.description}</p>
      <p className="disruption-card__window">
        {t("disruption.from")} {formatLisbonDateTime(disruption.starts_at, locale)}
        {disruption.ends_at && (
          <>
            {" "}
            {t("disruption.until")} {formatLisbonDateTime(disruption.ends_at, locale)}
          </>
        )}
      </p>
    </div>
  );
}

/** Active and upcoming disruptions, filtered by line or stop (FR-INF-08). */
export function DisruptionsPage() {
  const { t } = useI18n();
  const { network } = useConsultation();
  const [lineId, setLineId] = useState("");
  const [stopId, setStopId] = useState("");
  // What the form holds, and what the last Search applied: the words and the period apply together, on Search or
  // Enter in any field (TD-014, TD-016).
  const [draft, setDraft] = useState(EMPTY_SEARCH);
  const [applied, setApplied] = useState(EMPTY_SEARCH);
  const field = (key: keyof DisruptionSearch) => ({
    value: draft[key],
    onChange: (e: { target: { value: string } }) => setDraft((d) => ({ ...d, [key]: e.target.value })),
  });

  const lines = useResource(useCallback(() => network.listLines(), [network]));
  const stops = useResource(useCallback(() => network.listStops(), [network]));
  const disruptions = useResource(
    useCallback(
      () => network.listDisruptions({ lineId: lineId || undefined, stopId: stopId || undefined }),
      [network, lineId, stopId]
    )
  );

  // Resolved and withdrawn disruptions are history, not consultation (FR-INF-08: active and upcoming).
  const current = (disruptions.data ?? []).filter(isCurrent);
  const { fromAt, toAt } = periodInstants(applied.fromDay, applied.fromTime, applied.toDay, applied.toTime);
  const backwards = fromAt !== null && toAt !== null && instant(toAt) < instant(fromAt);
  const words = applied.words.trim();
  const found = current.filter(
    (d) =>
      (backwards || startsWithin(d, fromAt, toAt)) &&
      (!words || matchesQuery(`${disruptionTypeLabel(d.type, t)} ${d.description}`, words))
  );
  const { visible: shownDisruptions, more: shownDisruptionsMore, listRef: shownDisruptionsRef } = useShowMore(
    found,
    applied
  );
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setApplied(draft);
  };

  return (
    <section className="card" aria-labelledby="page-heading">
      <h2 id="page-heading">{t("page.disruptions.title")}</h2>
      <p>{t("page.disruptions.description")}</p>

      <div className="filter-row">
        <label className="form-field">
          <span>{t("consult.filterLine")}</span>
          <select
            className="form-input"
            value={lineId}
            aria-busy={lines.loading}
            onChange={(e) => setLineId(e.target.value)}
          >
            <option value="">{lines.loading ? t("consult.loading") : t("consult.all")}</option>
            {(lines.data ?? []).map((line) => (
              <option key={line.line_id} value={line.line_id}>
                {line.code} {line.name}
              </option>
            ))}
          </select>
        </label>
        <label className="form-field">
          <span>{t("consult.filterStop")}</span>
          <select
            className="form-input"
            value={stopId}
            aria-busy={stops.loading}
            onChange={(e) => setStopId(e.target.value)}
          >
            <option value="">{stops.loading ? t("consult.loading") : t("consult.all")}</option>
            {(stops.data ?? []).map((stop) => (
              <option key={stop.stop_id} value={stop.stop_id}>
                {stop.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <form className="search-form disruption-search" role="search" onSubmit={submit}>
        <label className="form-field disruption-search__words">
          <span>{t("consult.disruptionSearch")}</span>
          <input className="form-input" type="search" maxLength={200} {...field("words")} />
        </label>
        <label className="form-field disruption-search__day">
          <span>{t("consult.filterFrom")}</span>
          <input className="form-input" type="date" {...field("fromDay")} />
        </label>
        <label className="form-field disruption-search__time">
          <span>{t("consult.filterFromTime")}</span>
          <input className="form-input" type="time" disabled={!draft.fromDay} {...field("fromTime")} />
        </label>
        <label className="form-field disruption-search__day">
          <span>{t("consult.filterTo")}</span>
          <input className="form-input" type="date" {...field("toDay")} />
        </label>
        <label className="form-field disruption-search__time">
          <span>{t("consult.filterToTime")}</span>
          <input className="form-input" type="time" disabled={!draft.toDay} {...field("toTime")} />
        </label>
        <p className="form-hint disruption-search__hint">{t("consult.filterPeriodHint")}</p>
        <button type="submit" className="btn-primary">
          {t("consult.search")}
        </button>
      </form>
      {backwards && (
        <p className="feedback-warning" role="status">
          {t("consult.filterBackwards")}
        </p>
      )}
      {/* Without the lists the filters offer only "All"; say why and let the passenger retry. */}
      {lines.error && <ErrorNotice error={lines.error} onRetry={lines.reload} />}
      {stops.error && <ErrorNotice error={stops.error} onRetry={stops.reload} />}

      {disruptions.error ? (
        <ErrorNotice error={disruptions.error} onRetry={disruptions.reload} />
      ) : disruptions.loading || !disruptions.data ? (
        <Loading />
      ) : current.length === 0 ? (
        <p>{t("consult.noDisruptions")}</p>
      ) : found.length === 0 ? (
        <p role="status">{t("list.noMatch")}</p>
      ) : (
        <>
          <ul ref={shownDisruptionsRef} className="notice-list">
            {shownDisruptions.map((d) => (
              <li key={d.disruption_id}>
                <DisruptionSummary disruption={d} />
              </li>
            ))}
          </ul>
          {shownDisruptionsMore}
        </>
      )}
    </section>
  );
}
