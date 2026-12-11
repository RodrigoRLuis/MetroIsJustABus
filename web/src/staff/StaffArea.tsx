import { useCallback, useMemo, useState, type ReactNode } from "react";
import { CoreAdminClient } from "../api/coreAdmin";
import { TicketingAdminClient } from "../api/ticketingAdmin";
import type { BackendClient } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { matchRoute, NavLink } from "../router";
import { useHeightVariable } from "../shell/ListSearch";
import { useCompactOnScroll } from "../shell/Shell";
import { ActivityPage } from "./ActivityPage";
import { AuditPage } from "./AuditPage";
import { DisruptionPage } from "./DisruptionPage";
import { DisruptionsPage } from "./DisruptionsPage";
import { LinesPage } from "./LinesPage";
import { OccupancyPage } from "./OccupancyPage";
import { SchedulePage } from "./SchedulePage";
import { SchedulesPage } from "./SchedulesPage";
import { StaffProvider, StaffTitle } from "./shared";
import { StaffAccountsPage } from "./StaffAccountsPage";
import { StopsPage } from "./StopsPage";
import { TicketsPage } from "./TicketsPage";
import { TicketTypesPage } from "./TicketTypesPage";
import { TripsPage } from "./TripsPage";
import { ValidationsPage } from "./ValidationsPage";

/**
 * The staff sections, twelve so the grid fills whole rows of 3, 4 or 6 (redesign-web-shell TD-017). System status is
 * in the top bar menu for everyone; for staff it still shows this grid.
 */
const SECTIONS: Array<{ to: string; label: TranslationKey }> = [
  { to: "/staff/stops", label: "staff.menu.stops" },
  { to: "/staff/lines", label: "staff.menu.lines" },
  { to: "/staff/schedules", label: "staff.menu.schedules" },
  { to: "/staff/trips", label: "staff.menu.trips" },
  { to: "/staff/disruptions", label: "staff.menu.disruptions" },
  { to: "/staff/ticket-types", label: "staff.menu.ticketTypes" },
  { to: "/staff/tickets", label: "staff.menu.tickets" },
  { to: "/staff/validations", label: "staff.menu.validations" },
  { to: "/staff/occupancy", label: "staff.menu.occupancy" },
  { to: "/staff/activity", label: "staff.menu.activity" },
  { to: "/staff/audit", label: "staff.menu.audit" },
  { to: "/staff/accounts", label: "staff.menu.accounts" },
];

/**
 * The staff sections as a grid of equal buttons above the screen, the open one filled, as the screen tabs are
 * (TD-017). It stays under the top bar, and its height moves the screen's own sticky search forms below it. On a
 * phone it slides away while the user scrolls down and comes back when they scroll up, as the top bar compacts
 * (TD-013): its four rows would otherwise take a third of the window.
 */
export function StaffFrame({
  path,
  navigate,
  children,
}: {
  path: string;
  navigate: (to: string) => void;
  children: ReactNode;
}) {
  const { t } = useI18n();
  const [frame, setFrame] = useState<HTMLDivElement | null>(null);
  const [nav, setNav] = useState<HTMLElement | null>(null);
  useHeightVariable(nav, "--staff-nav-h", frame);
  const navHidden = useCompactOnScroll();
  return (
    <div className={navHidden ? "staff-area staff-area--nav-hidden" : "staff-area"} ref={setFrame}>
      <nav className="staff-nav" aria-label={t("staff.menu.label")} ref={setNav}>
        {SECTIONS.map((section) => (
          <NavLink key={section.to} to={section.to} currentPath={path} onNavigate={navigate} className="staff-nav__item">
            {t(section.label)}
          </NavLink>
        ))}
      </nav>
      {children}
    </div>
  );
}

function AccessNotice({ onSignIn }: { onSignIn?: () => void }) {
  const { t } = useI18n();
  const { sessionExpired } = useAuth();
  return (
    <section className="card" aria-labelledby="page-heading">
      <h2 id="page-heading">{t("page.staff.deniedTitle")}</h2>
      {sessionExpired && <p role="alert">{t("auth.sessionExpired")}</p>}
      <p role="alert">{t("page.staff.deniedDescription")}</p>
      {onSignIn && (
        <button type="button" className="btn-primary" onClick={onSignIn}>
          {t("page.staff.signInCta")}
        </button>
      )}
    </section>
  );
}

/**
 * The staff screens, shown to the staff role only. The role read from the token is a hint: every
 * request carries the token and core decides, so a 403 falls back to the access notice (TD-001).
 */
export function StaffArea({
  path,
  core,
  ticketing,
  navigate,
}: {
  path: string;
  core: BackendClient;
  ticketing: BackendClient;
  navigate: (to: string) => void;
}) {
  const { t } = useI18n();
  const { token, claims } = useAuth();
  const admin = useMemo(() => new CoreAdminClient(core), [core]);
  const ticketingAdmin = useMemo(() => new TicketingAdminClient(ticketing), [ticketing]);
  // Keyed by token: signing in again as staff clears an earlier refusal.
  const [deniedToken, setDeniedToken] = useState<string | null>(null);
  const deny = useCallback(() => setDeniedToken(token), [token]);

  if (!token || claims?.role !== "staff" || deniedToken === token) {
    return <AccessNotice onSignIn={claims ? undefined : () => navigate("/account")} />;
  }

  const page = () => {
    const schedule = matchRoute("/staff/schedules/:scheduleId", path);
    if (schedule) {
      return <SchedulePage key={schedule.scheduleId} scheduleId={schedule.scheduleId} />;
    }
    const disruption = matchRoute("/staff/disruptions/:disruptionId", path);
    if (disruption) {
      return <DisruptionPage key={disruption.disruptionId} disruptionId={disruption.disruptionId} />;
    }
    switch (path) {
      case "/staff/stops":
        return <StopsPage />;
      case "/staff/lines":
        return <LinesPage />;
      case "/staff/schedules":
        return <SchedulesPage />;
      case "/staff/trips":
        return <TripsPage />;
      case "/staff/disruptions":
        return <DisruptionsPage />;
      case "/staff/ticket-types":
        return <TicketTypesPage />;
      case "/staff/tickets":
        return <TicketsPage />;
      case "/staff/validations":
        return <ValidationsPage />;
      case "/staff/occupancy":
        return <OccupancyPage />;
      case "/staff/activity":
        return <ActivityPage />;
      case "/staff/audit":
        return <AuditPage />;
      case "/staff/accounts":
        return <StaffAccountsPage />;
      default:
        // The sections are the grid above; the landing screen only says what they cover (TD-017).
        return (
          <>
            <StaffTitle>{t("page.staff.title")}</StaffTitle>
            <section className="card" aria-labelledby="page-heading">
              <p className="staff-intro">{t("page.staff.description")}</p>
            </section>
          </>
        );
    }
  };

  return (
    <StaffProvider admin={admin} ticketing={ticketingAdmin} token={token} deny={deny}>
      <StaffFrame path={path} navigate={navigate}>
        {page()}
      </StaffFrame>
    </StaffProvider>
  );
}
