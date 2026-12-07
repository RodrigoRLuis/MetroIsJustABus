import { useCallback, useState } from "react";
import type { Disruption, DisruptionStatus } from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import { formatLisbonDateTime } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { disruptionTypeLabel, ErrorNotice, Loading, useConsultation } from "./shared";

const STATUS_KEY: Record<DisruptionStatus, TranslationKey> = {
  active: "disruption.status.active",
  planned: "disruption.status.planned",
  resolved: "disruption.status.resolved",
  withdrawn: "disruption.status.withdrawn",
};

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
      {/* Without the lists the filters offer only "All"; say why and let the passenger retry. */}
      {lines.error && <ErrorNotice error={lines.error} onRetry={lines.reload} />}
      {stops.error && <ErrorNotice error={stops.error} onRetry={stops.reload} />}

      {disruptions.error ? (
        <ErrorNotice error={disruptions.error} onRetry={disruptions.reload} />
      ) : disruptions.loading || !disruptions.data ? (
        <Loading />
      ) : current.length === 0 ? (
        <p>{t("consult.noDisruptions")}</p>
      ) : (
        <ul className="notice-list">
          {current.map((d) => (
            <li key={d.disruption_id}>
              <DisruptionSummary disruption={d} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
