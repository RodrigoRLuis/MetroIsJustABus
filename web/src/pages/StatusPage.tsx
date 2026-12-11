import type { ServiceClients, ServiceName } from "../api/services";
import { useServiceHealth } from "../api/useServiceHealth";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";

const SERVICE_LABEL_KEY: Record<ServiceName, TranslationKey> = {
  core: "service.core",
  ticketing: "service.ticketing",
  notification: "service.notification",
};

/**
 * Each backend's health, read when the screen opens and on Check again (redesign-web-shell TD-007). It replaces
 * the shell's banner: every other screen shows only the failures of the backends it uses.
 */
export function StatusPage({ clients, titleAbove = false }: { clients: ServiceClients; titleAbove?: boolean }) {
  const { t } = useI18n();
  const { health, refresh } = useServiceHealth(clients);
  // Among the staff sections the title sits above the block, as on every staff screen (TD-017).
  const title = (
    <h2 id="page-heading" className={titleAbove ? "page-title" : undefined}>
      {t("status.title")}
    </h2>
  );
  const card = (
    <section className="card" aria-labelledby="page-heading">
      {!titleAbove && title}
      <p>{t("status.description")}</p>
      <ul className="status-grid" aria-live="polite">
        {(Object.keys(health) as ServiceName[]).map((name) => {
          const state = health[name];
          const pillClass =
            state.status === "ready" ? "status-pill--ready" : state.status === "degraded" ? "status-pill--degraded" : "";
          const statusLabel =
            state.status === "ready"
              ? t("status.ready")
              : state.status === "degraded"
                ? t("status.degraded")
                : t("status.checking");
          return (
            <li className="status-item" key={name} data-testid={`status-${name}`}>
              <span>{t(SERVICE_LABEL_KEY[name])}</span>
              <span className={pillClass}>{statusLabel}</span>
              {state.status === "degraded" && (state.errorCode || state.correlationId) && (
                <span className="status-item__detail">
                  {state.errorCode ? `${t("status.errorCode")}: ${state.errorCode}` : ""}
                  {state.errorCode && state.correlationId ? " · " : ""}
                  {state.correlationId ? `${t("status.correlationId")}: ${state.correlationId}` : ""}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      <div className="btn-row btn-row--center">
        <button type="button" className="btn-secondary" onClick={() => void refresh()}>
          {t("status.checkAgain")}
        </button>
      </div>
    </section>
  );
  return titleAbove ? (
    <>
      {title}
      {card}
    </>
  ) : (
    card
  );
}
