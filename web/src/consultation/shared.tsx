import { createContext, useContext, type ReactNode } from "react";
import type { ApiError } from "../api/client";
import type { CoreNetworkClient, Disruption, Stop } from "../api/coreNetwork";
import type { Resource } from "../api/useResource";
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

/** Disruptions affecting any of several items (a departure's trip and line), each counted once. */
export function affectingAny(
  disruptions: Disruption[] | null,
  items: Array<[Scope, string]>
): Disruption[] {
  const found = new Map<string, Disruption>();
  for (const [scope, id] of items) {
    for (const d of affecting(disruptions, scope, id)) {
      found.set(d.disruption_id, d);
    }
  }
  return [...found.values()];
}

const TYPE_KEY: Record<Disruption["type"], TranslationKey> = {
  delay: "disruption.type.delay",
  cancellation: "disruption.type.cancellation",
  diversion: "disruption.type.diversion",
};

export function disruptionTypeLabel(type: Disruption["type"], t: (key: TranslationKey) => string) {
  return t(TYPE_KEY[type]);
}

/** What a disruption does to a line or stop ("Cancelled"), for the tables' Disruptions column. */
const EFFECT_KEY: Record<Disruption["type"], TranslationKey> = {
  delay: "disruption.effect.delay",
  cancellation: "disruption.effect.cancellation",
  diversion: "disruption.effect.diversion",
};

/**
 * Marks an affected line, stop or trip. The text says what is wrong, so the highlight does not rely
 * on colour alone (WCAG 2.1 AA, 1.4.1). In a table under a Disruptions heading, `compact` drops the word
 * "Disruption" and says what happens to the line or stop, "Cancelled" rather than "Cancellation"; a planned one
 * keeps "Planned:" (redesign-web-shell TD-010).
 */
export function DisruptionBadge({ disruptions, compact = false }: { disruptions: Disruption[]; compact?: boolean }) {
  const { t } = useI18n();
  if (disruptions.length === 0) {
    return null;
  }
  const active = disruptions.some((d) => d.status === "active");
  const label = (d: Disruption) => (compact ? t(EFFECT_KEY[d.type]) : disruptionTypeLabel(d.type, t));
  const types = [...new Set(disruptions.map(label))].join(", ");
  return (
    <span
      className={`disruption-badge ${active ? "disruption-badge--active" : "disruption-badge--planned"}`}
      data-testid="disruption-badge"
    >
      {compact
        ? active
          ? types
          : `${t("disruption.badge.plannedShort")}: ${types}`
        : `${active ? t("disruption.badge.active") : t("disruption.badge.planned")}: ${types}`}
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

const NOT_FOUND_CODES = new Set(["LINE_NOT_FOUND", "STOP_NOT_FOUND", "TRIP_NOT_FOUND"]);
// nginx answers 502 or 504 with an HTML page when core's container is down or does not answer.
const GATEWAY_STATUSES = new Set([502, 504]);

/** A failure that may pass: the backend is down, did not answer, or nginx could not reach it. */
export function isUnavailable(error: ApiError): boolean {
  return (
    error.code === "DEPENDENCY_UNAVAILABLE" ||
    error.code === "REQUEST_TIMEOUT" ||
    GATEWAY_STATUSES.has(error.status)
  );
}

/**
 * Clients branch on error.code, never on the message (config.yaml, Errors). `detail` marks the read
 * of the screen's own line, stop or trip, where a malformed id (VALIDATION_ERROR) means it does not
 * exist; elsewhere a VALIDATION_ERROR is a rejected value such as a date.
 */
export function ErrorNotice({
  error,
  onRetry,
  detail = false,
}: {
  error: ApiError;
  onRetry: () => void;
  detail?: boolean;
}) {
  const { t } = useI18n();
  const notFound =
    NOT_FOUND_CODES.has(error.code) || (detail && error.code === "VALIDATION_ERROR");
  const invalid = !notFound && error.code === "VALIDATION_ERROR";
  const unavailable = isUnavailable(error);
  const message = notFound
    ? t("consult.error.notFound")
    : invalid
      ? t("consult.error.invalid")
      : unavailable
        ? t("consult.error.unavailable")
        : t("consult.error.generic");
  return (
    <div className="feedback-error" role="alert">
      <p>
        {message}
        {error.correlationId ? ` (${t("status.correlationId")}: ${error.correlationId})` : ""}
      </p>
      {!notFound && !invalid && (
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

/**
 * Names stops from the stops list. Deactivated stops are not listed, so a name missing from a loaded
 * list is a stop no longer in service; while the list loads or after it fails the name is just not
 * known yet, and the screen shows the failure with a retry.
 */
export function useStopName(stops: Resource<Stop[]>) {
  const { t } = useI18n();
  const names = new Map((stops.data ?? []).map((s) => [s.stop_id, s.name]));
  return (stopId: string) =>
    names.get(stopId) ??
    (stops.data
      ? t("consult.unknownStop")
      : stops.error
        ? t("consult.stopNameUnavailable")
        : t("consult.loading"));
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
