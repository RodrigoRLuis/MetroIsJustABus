import { useMemo } from "react";
import { CoreAccountsClient } from "./api/coreAccounts";
import { CoreNetworkClient } from "./api/coreNetwork";
import { NotificationClient } from "./api/notification";
import { createServiceClients, type ServiceClients } from "./api/services";
import { TicketingClient } from "./api/ticketing";
import { AuthProvider, systemClock, useAuth, type Clock } from "./auth/AuthContext";
import { DisruptionsPage } from "./consultation/DisruptionsPage";
import { LinePage } from "./consultation/LinePage";
import { LinesPage } from "./consultation/LinesPage";
import { ConsultationProvider } from "./consultation/shared";
import { StopPage } from "./consultation/StopPage";
import { TripPage } from "./consultation/TripPage";
import { useI18n } from "./i18n";
import { NotificationsPage } from "./notifications/NotificationsPage";
import { SubscriptionsProvider } from "./notifications/SubscriptionsContext";
import { SubscriptionsPage } from "./notifications/SubscriptionsPage";
import { UnreadNotificationsProvider } from "./notifications/UnreadContext";
import { AccountPage } from "./pages/AccountPage";
import { HomePage } from "./pages/HomePage";
import { StatusPage } from "./pages/StatusPage";
import { Footer, TopBar } from "./shell/Shell";
import { StaffArea, StaffFrame } from "./staff/StaffArea";
import { ThemeProvider } from "./theme/ThemeContext";
import { TicketsPage } from "./tickets/TicketsPage";
import { matchRoute, useRouter } from "./router";

function AppShell({ clients, nowSeconds }: { clients: ServiceClients; nowSeconds: Clock }) {
  const { t } = useI18n();
  const { path, navigate } = useRouter();
  const { claims } = useAuth();
  const network = useMemo(() => new CoreNetworkClient(clients.core.http), [clients]);
  const ticketing = useMemo(() => new TicketingClient(clients.ticketing.http), [clients]);
  const notification = useMemo(() => new NotificationClient(clients.notification.http), [clients]);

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
    if (path === "/staff" || path.startsWith("/staff/")) {
      return <StaffArea path={path} core={clients.core.http} ticketing={clients.ticketing.http} navigate={navigate} />;
    }
    const trip = matchRoute("/trips/:tripId", path);
    if (trip) {
      return <TripPage key={trip.tripId} tripId={trip.tripId} ticketing={ticketing} />;
    }

    switch (path) {
      case "/":
        return <HomePage ticketing={ticketing} />;
      case "/lines":
        return <LinesPage tab="lines" />;
      case "/stops":
        return <LinesPage tab="stops" />;
      case "/disruptions":
        return <DisruptionsPage />;
      case "/tickets":
        return <TicketsPage ticketing={ticketing} tab="buy" />;
      case "/tickets/mine":
        return <TicketsPage ticketing={ticketing} tab="mine" />;
      case "/subscriptions":
        return <SubscriptionsPage />;
      case "/notifications":
        return <NotificationsPage />;
      case "/account":
        return <AccountPage />;
      case "/status":
        // Staff keep their sections above it, as on their other screens (redesign-web-shell TD-017).
        return claims?.role === "staff" ? (
          <StaffFrame path={path} navigate={navigate}>
            <StatusPage clients={clients} titleAbove />
          </StaffFrame>
        ) : (
          <StatusPage clients={clients} />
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

  // No shell-wide health read or banner: each screen shows the failures of the backends it uses, and
  // /status shows every backend (redesign-web-shell TD-007).
  return (
    <ConsultationProvider network={network} navigate={navigate} nowSeconds={nowSeconds}>
      <SubscriptionsProvider client={notification}>
        <UnreadNotificationsProvider client={notification}>
          <div className="app-shell">
            <TopBar path={path} navigate={navigate} />
            <main className="app-main">{renderPage()}</main>
            <Footer />
          </div>
        </UnreadNotificationsProvider>
      </SubscriptionsProvider>
    </ConsultationProvider>
  );
}

export function App({ clients, nowSeconds }: { clients?: ServiceClients; nowSeconds?: Clock }) {
  const resolvedClients = useMemo(() => clients ?? createServiceClients(), [clients]);
  const accountsClient = useMemo(() => new CoreAccountsClient(resolvedClients.core.http), [resolvedClients]);

  return (
    <ThemeProvider>
      <AuthProvider accountsClient={accountsClient} nowSeconds={nowSeconds}>
        <AppShell clients={resolvedClients} nowSeconds={nowSeconds ?? systemClock} />
      </AuthProvider>
    </ThemeProvider>
  );
}
