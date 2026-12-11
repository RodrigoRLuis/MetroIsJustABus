import { useCallback, useMemo, useState } from "react";
import { CoreAdminClient } from "../api/coreAdmin";
import { TicketingAdminClient } from "../api/ticketingAdmin";
import type { BackendClient } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { matchRoute, NavLink } from "../router";
import { ActivityPage } from "./ActivityPage";
import { AuditPage } from "./AuditPage";
import { DisruptionPage } from "./DisruptionPage";
import { DisruptionsPage } from "./DisruptionsPage";
import { LinesPage } from "./LinesPage";
import { OccupancyPage } from "./OccupancyPage";
import { SchedulePage } from "./SchedulePage";
import { SchedulesPage } from "./SchedulesPage";
import { StaffProvider } from "./shared";
import { StaffAccountsPage } from "./StaffAccountsPage";
import { StopsPage } from "./StopsPage";
import { TicketsPage } from "./TicketsPage";
import { TicketTypesPage } from "./TicketTypesPage";
import { TripsPage } from "./TripsPage";
import { ValidationsPage } from "./ValidationsPage";

const SECTIONS: Array<{ to: string; label: TranslationKey; description: TranslationKey }> = [
  { to: "/staff/stops", label: "staff.menu.stops", description: "staff.menu.stopsDescription" },
  { to: "/staff/lines", label: "staff.menu.lines", description: "staff.menu.linesDescription" },
  {
    to: "/staff/schedules",
    label: "staff.menu.schedules",
    description: "staff.menu.schedulesDescription",
  },
  { to: "/staff/trips", label: "staff.menu.trips", description: "staff.menu.tripsDescription" },
  {
    to: "/staff/disruptions",
    label: "staff.menu.disruptions",
    description: "staff.menu.disruptionsDescription",
  },
  {
    to: "/staff/ticket-types",
    label: "staff.menu.ticketTypes",
    description: "staff.menu.ticketTypesDescription",
  },
  { to: "/staff/tickets", label: "staff.menu.tickets", description: "staff.menu.ticketsDescription" },
  {
    to: "/staff/validations",
    label: "staff.menu.validations",
    description: "staff.menu.validationsDescription",
  },
  {
    to: "/staff/occupancy",
    label: "staff.menu.occupancy",
    description: "staff.menu.occupancyDescription",
  },
  {
    to: "/staff/activity",
    label: "staff.menu.activity",
    description: "staff.menu.activityDescription",
  },
  { to: "/staff/audit", label: "staff.menu.audit", description: "staff.menu.auditDescription" },
  {
    to: "/staff/accounts",
    label: "staff.menu.accounts",
    description: "staff.menu.accountsDescription",
  },
];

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
        return (
          <section className="card" aria-labelledby="page-heading">
            <h2 id="page-heading">{t("page.staff.title")}</h2>
            <p>{t("page.staff.description")}</p>
            <ul className="item-list staff-menu">
              {SECTIONS.map((section) => (
                <li key={section.to}>
                  <NavLink to={section.to} currentPath={path} onNavigate={navigate}>
                    {t(section.label)}
                  </NavLink>
                  <p className="form-hint">{t(section.description)}</p>
                </li>
              ))}
            </ul>
          </section>
        );
    }
  };

  return (
    <StaffProvider admin={admin} ticketing={ticketingAdmin} token={token} deny={deny}>
      <nav className="staff-nav" aria-label={t("staff.menu.label")}>
        {SECTIONS.map((section) => (
          <NavLink
            key={section.to}
            to={section.to}
            currentPath={path}
            onNavigate={navigate}
            className="nav-link"
          >
            {t(section.label)}
          </NavLink>
        ))}
      </nav>
      {page()}
    </StaffProvider>
  );
}
