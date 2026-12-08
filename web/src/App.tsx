import { useMemo } from "react";
import { CoreAccountsClient } from "./api/coreAccounts";
import { CoreNetworkClient } from "./api/coreNetwork";
import { NotificationClient } from "./api/notification";
import { createServiceClients, type ServiceClients, type ServiceName } from "./api/services";
import { TicketingClient } from "./api/ticketing";
import { useServiceHealth } from "./api/useServiceHealth";
import { AuthProvider, systemClock, useAuth, type Clock } from "./auth/AuthContext";
import { DisruptionsPage } from "./consultation/DisruptionsPage";
import { LinePage } from "./consultation/LinePage";
import { LinesPage } from "./consultation/LinesPage";
import { ConsultationProvider } from "./consultation/shared";
import { StopPage } from "./consultation/StopPage";
import { TripPage } from "./consultation/TripPage";
import { useI18n } from "./i18n";
import type { TranslationKey } from "./i18n/en";
import { NotificationsPage } from "./notifications/NotificationsPage";
import { SubscriptionsProvider } from "./notifications/SubscriptionsContext";
import { SubscriptionsPage } from "./notifications/SubscriptionsPage";
import { AccountPage } from "./pages/AccountPage";
import { TicketsPage } from "./tickets/TicketsPage";
import { matchRoute, NavLink, useRouter } from "./router";

const SERVICE_LABEL_KEY: Record<ServiceName, TranslationKey> = {
  core: "service.core",
  ticketing: "service.ticketing",
  notification: "service.notification",
};

function AppShell({ clients, nowSeconds }: { clients: ServiceClients; nowSeconds: Clock }) {
  const { locale, setLocale, t } = useI18n();
  const { path, navigate } = useRouter();
  const { health, refresh } = useServiceHealth(clients);
  const { claims } = useAuth();
  const network = useMemo(() => new CoreNetworkClient(clients.core.http), [clients]);
  const ticketing = useMemo(() => new TicketingClient(clients.ticketing.http), [clients]);
  const notification = useMemo(
    () => new NotificationClient(clients.notification.http),
    [clients]
  );

  const isStaff = claims?.role === "staff";
  const isStaffArea = path.startsWith("/staff");
  const degradedServices = (Object.keys(health) as ServiceName[]).filter(
    (name) => health[name].status === "degraded"
  );

  const renderPage = () => {
    // Detail pages carry an id in the path; the key remounts the page when the id changes.
    const line = matchRoute("/lines/:lineId", path);
    if (line) {
      return <LinePage key={line.lineId} lineId={line.lineId} />;
    }
    const stop = matchRoute("/stops/:stopId", path);
    if (stop) {
      return <StopPage key={stop.stopId} stopId={stop.stopId} />;
    }
    const trip = matchRoute("/trips/:tripId", path);
    if (trip) {
      return <TripPage key={trip.tripId} tripId={trip.tripId} ticketing={ticketing} />;
    }

    switch (path) {
      case "/":
        return (
          <section className="card" aria-labelledby="page-heading">
            <h2 id="page-heading">{t("page.home.title")}</h2>
            <p>{t("page.home.description")}</p>
          </section>
        );
      case "/lines":
        return <LinesPage />;
      case "/disruptions":
        return <DisruptionsPage />;
      case "/tickets":
        return <TicketsPage ticketing={ticketing} />;
      case "/subscriptions":
        return <SubscriptionsPage />;
      case "/notifications":
        return <NotificationsPage />;
      case "/account":
        return <AccountPage />;
      case "/staff":
        if (!isStaff) {
          return (
            <section className="card" aria-labelledby="page-heading">
              <h2 id="page-heading">{t("page.staff.deniedTitle")}</h2>
              <p role="alert">{t("page.staff.deniedDescription")}</p>
              {!claims && (
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => navigate("/account")}
                >
                  {t("page.staff.signInCta")}
                </button>
              )}
            </section>
          );
        }
        return (
          <section className="card" aria-labelledby="page-heading">
            <h2 id="page-heading">{t("page.staff.title")}</h2>
            <p>{t("page.staff.description")}</p>
            <p role="note">{t("page.staff.notice")}</p>
          </section>
        );
      default:
        return (
          <section className="card" aria-labelledby="page-heading">
            <h2 id="page-heading">{t("page.notFound.title")}</h2>
            <p>{t("page.notFound.description")}</p>
            <button type="button" className="btn-secondary" onClick={() => navigate("/")}>
              {t("page.notFound.backHome")}
            </button>
          </section>
        );
    }
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-header__top">
          <div>
            <h1 className="app-brand">{t("app.name")}</h1>
            <span className="area-badge" data-testid="area-badge">
              {isStaffArea && isStaff ? t("nav.areaStaff") : t("nav.areaPassenger")}
            </span>
          </div>

          <div className="lang-switcher" role="group" aria-label={t("lang.label")}>
            <button
              type="button"
              className="lang-btn"
              aria-pressed={locale === "en"}
              onClick={() => setLocale("en")}
            >
              {t("lang.en")}
            </button>
            <button
              type="button"
              className="lang-btn"
              aria-pressed={locale === "pt"}
              onClick={() => setLocale("pt")}
            >
              {t("lang.pt")}
            </button>
          </div>
        </div>

        <nav className="app-nav" aria-label={t("nav.mainLabel")}>
          <NavLink to="/" currentPath={path} onNavigate={navigate} className="nav-link">
            {t("nav.home")}
          </NavLink>
          <NavLink
            to="/lines"
            sections={["/stops", "/trips"]}
            currentPath={path}
            onNavigate={navigate}
            className="nav-link"
          >
            {t("nav.lines")}
          </NavLink>
          <NavLink
            to="/disruptions"
            currentPath={path}
            onNavigate={navigate}
            className="nav-link"
          >
            {t("nav.disruptions")}
          </NavLink>
          <NavLink to="/tickets" currentPath={path} onNavigate={navigate} className="nav-link">
            {t("nav.tickets")}
          </NavLink>
          <NavLink
            to="/subscriptions"
            currentPath={path}
            onNavigate={navigate}
            className="nav-link"
          >
            {t("nav.subscriptions")}
          </NavLink>
          <NavLink
            to="/notifications"
            currentPath={path}
            onNavigate={navigate}
            className="nav-link"
          >
            {t("nav.notifications")}
          </NavLink>
          <NavLink to="/account" currentPath={path} onNavigate={navigate} className="nav-link">
            {t("nav.account")}
          </NavLink>
          {isStaff && (
            <NavLink to="/staff" currentPath={path} onNavigate={navigate} className="nav-link">
              {t("nav.staff")}
            </NavLink>
          )}
        </nav>
      </header>

      <main className="app-main">
        {degradedServices.length > 0 && (
          <div className="degraded-banner" role="alert" data-testid="degraded-banner">
            <strong>{t("status.degradedBanner")}</strong>
            <ul className="degraded-banner__list">
              {degradedServices.map((name) => {
                const state = health[name];
                return (
                  <li key={name}>
                    {t(SERVICE_LABEL_KEY[name])}: {t("status.degraded")}
                    {state.errorCode ? ` (${t("status.errorCode")}: ${state.errorCode})` : ""}
                    {state.correlationId
                      ? ` — ${t("status.correlationId")}: ${state.correlationId}`
                      : ""}
                  </li>
                );
              })}
            </ul>
            <button type="button" className="btn-secondary" onClick={() => void refresh()}>
              {t("status.retry")}
            </button>
          </div>
        )}

        <ConsultationProvider network={network} navigate={navigate} nowSeconds={nowSeconds}>
          <SubscriptionsProvider client={notification}>{renderPage()}</SubscriptionsProvider>
        </ConsultationProvider>

        <section className="card" aria-labelledby="status-heading">
          <h2 id="status-heading">{t("status.title")}</h2>
          <div className="status-grid">
            {(Object.keys(health) as ServiceName[]).map((name) => {
              const state = health[name];
              const pillClass =
                state.status === "ready"
                  ? "status-pill--ready"
                  : state.status === "degraded"
                    ? "status-pill--degraded"
                    : "";
              const statusLabel =
                state.status === "ready"
                  ? t("status.ready")
                  : state.status === "degraded"
                    ? t("status.degraded")
                    : t("status.checking");
              return (
                <div className="status-item" key={name} data-testid={`status-${name}`}>
                  <span>{t(SERVICE_LABEL_KEY[name])}</span>
                  <span className={pillClass}>{statusLabel}</span>
                </div>
              );
            })}
          </div>
        </section>
      </main>
    </div>
  );
}

export function App({ clients, nowSeconds }: { clients?: ServiceClients; nowSeconds?: Clock }) {
  const resolvedClients = useMemo(() => clients ?? createServiceClients(), [clients]);
  const accountsClient = useMemo(
    () => new CoreAccountsClient(resolvedClients.core.http),
    [resolvedClients]
  );

  return (
    <AuthProvider accountsClient={accountsClient} nowSeconds={nowSeconds}>
      <AppShell clients={resolvedClients} nowSeconds={nowSeconds ?? systemClock} />
    </AuthProvider>
  );
}
