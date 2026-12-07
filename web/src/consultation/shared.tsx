import { createContext, useContext, type ReactNode } from "react";
import type { ApiError } from "../api/client";
import type { CoreNetworkClient, Disruption, Stop } from "../api/coreNetwork";
import type { Clock } from "../auth/AuthContext";
import type { ClockTime } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { NavLink } from "../router";

interface ConsultationContextValue {
  network: CoreNetworkClient;
  navigate: (to: string) => void;
  nowSeconds: Clock;
}

const ConsultationContext = createContext<ConsultationContextValue | null>(null);

export function ConsultationProvider({
  children,
  ...value
}: ConsultationContextValue & { children: ReactNode }) {
  return <ConsultationContext.Provider value={value}>{children}</ConsultationContext.Provider>;
}

export function useConsultation(): ConsultationContextValue {
  const ctx = useContext(ConsultationContext);
  if (!ctx) {
    throw new Error("useConsultation must be used within a ConsultationProvider");
  }
  return ctx;
}

export function Link({ to, children }: { to: string; children: ReactNode }) {
  const { navigate } = useConsultation();
  return (
    <NavLink to={to} currentPath="" onNavigate={navigate}>
      {children}
    </NavLink>
  );
}

// ---- Disruptions (FR-INF-07, NFR-USA-02) ----

type Scope = "line" | "stop" | "trip";

const SCOPE_IDS: Record<Scope, "line_ids" | "stop_ids" | "trip_ids"> = {
  line: "line_ids",
  stop: "stop_ids",
  trip: "trip_ids",
};

/** Active and planned disruptions whose expanded scope includes the line, stop or trip. */
export function affecting(disruptions: Disruption[] | null, scope: Scope, id: string): Disruption[] {
  return (disruptions ?? []).filter(
    (d) => (d.status === "active" || d.status === "planned") && d[SCOPE_IDS[scope]].includes(id)
  );
}

const TYPE_KEY: Record<Disruption["type"], TranslationKey> = {
  delay: "disruption.type.delay",
  cancellation: "disruption.type.cancellation",
  diversion: "disruption.type.diversion",
};

export function disruptionTypeLabel(type: Disruption["type"], t: (key: TranslationKey) => string) {
  return t(TYPE_KEY[type]);
}

/**
 * Marks an affected line, stop or trip. The text says what is wrong, so the highlight does not rely
 * on colour alone (WCAG 2.1 AA, 1.4.1).
 */
export function DisruptionBadge({ disruptions }: { disruptions: Disruption[] }) {
  const { t } = useI18n();
  if (disruptions.length === 0) {
    return null;
  }
  const active = disruptions.some((d) => d.status === "active");
  const types = [...new Set(disruptions.map((d) => disruptionTypeLabel(d.type, t)))].join(", ");
  return (
    <span
      className={`disruption-badge ${active ? "disruption-badge--active" : "disruption-badge--planned"}`}
      data-testid="disruption-badge"
    >
      {active ? t("disruption.badge.active") : t("disruption.badge.planned")}: {types}
    </span>
  );
}

/** Shown when disruption data cannot be loaded; the rest of the screen keeps working. */
export function DisruptionsUnavailable({ onRetry }: { onRetry: () => void }) {
  const { t } = useI18n();
  return (
    <div className="feedback-error" role="status">
      <span>{t("disruption.unavailable")}</span>{" "}
      <button type="button" className="btn-secondary" onClick={onRetry}>
        {t("status.retry")}
      </button>
    </div>
  );
}

// ---- Errors and loading ----

const NOT_FOUND_CODES = new Set(["LINE_NOT_FOUND", "STOP_NOT_FOUND", "TRIP_NOT_FOUND", "VALIDATION_ERROR"]);

/** Clients branch on error.code, never on the message (config.yaml, Errors). */
export function ErrorNotice({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const { t } = useI18n();
  const notFound = NOT_FOUND_CODES.has(error.code);
  const unavailable = error.code === "DEPENDENCY_UNAVAILABLE" || error.code === "REQUEST_TIMEOUT";
  const message = notFound
    ? t("consult.error.notFound")
    : unavailable
      ? t("consult.error.unavailable")
      : t("consult.error.generic");
  return (
    <div className="feedback-error" role="alert">
      <p>
        {message}
        {error.correlationId ? ` (${t("status.correlationId")}: ${error.correlationId})` : ""}
      </p>
      {!notFound && (
        <button type="button" className="btn-secondary" onClick={onRetry}>
          {t("status.retry")}
        </button>
      )}
    </div>
  );
}

export function Loading() {
  const { t } = useI18n();
  return <p role="status">{t("consult.loading")}</p>;
}

// ---- Names and times ----

export function stopNames(stops: Stop[] | null): Map<string, string> {
  return new Map((stops ?? []).map((s) => [s.stop_id, s.name]));
}

/** Deactivated stops are not listed, so a name can be missing. */
export function useStopName(names: Map<string, string>) {
  const { t } = useI18n();
  return (stopId: string) => names.get(stopId) ?? t("consult.unknownStop");
}

export function ClockTimeText({ value }: { value: ClockTime }) {
  const { t } = useI18n();
  return (
    <>
      {value.time}
      {value.dayOffset > 0 && <span className="next-day"> ({t("time.nextDay")})</span>}
    </>
  );
}
