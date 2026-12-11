import { useCallback, useEffect, useState, type MouseEvent, type ReactNode } from "react";

export const PASSENGER_ROUTES = [
  "/",
  "/lines",
  "/lines/:lineId",
  "/stops",
  "/stops/:stopId",
  "/trips/:tripId",
  "/disruptions",
  "/tickets",
  "/tickets/mine",
  "/subscriptions",
  "/notifications",
  "/account",
  "/status",
] as const;

export const STAFF_ROUTES = [
  "/staff",
  "/staff/stops",
  "/staff/lines",
  "/staff/schedules",
  "/staff/schedules/:scheduleId",
  "/staff/trips",
  "/staff/disruptions",
  "/staff/disruptions/:disruptionId",
  "/staff/ticket-types",
  "/staff/tickets",
  "/staff/validations",
  "/staff/occupancy",
  "/staff/activity",
  "/staff/audit",
  "/staff/accounts",
] as const;

export type KnownRoute =
  | (typeof PASSENGER_ROUTES)[number]
  | (typeof STAFF_ROUTES)[number];

/** Matches "/lines/:lineId" style patterns; returns the decoded parameters or null. */
export function matchRoute(pattern: string, path: string): Record<string, string> | null {
  const patternParts = pattern.split("/").filter(Boolean);
  const pathParts = path.split("/").filter(Boolean);
  if (patternParts.length !== pathParts.length) {
    return null;
  }
  const params: Record<string, string> = {};
  for (let i = 0; i < patternParts.length; i += 1) {
    const expected = patternParts[i];
    if (expected.startsWith(":")) {
      try {
        params[expected.slice(1)] = decodeURIComponent(pathParts[i]);
      } catch {
        return null;
      }
    } else if (expected !== pathParts[i]) {
      return null;
    }
  }
  return params;
}

export function useRouter() {
  const [path, setPath] = useState<string>(() => window.location.pathname || "/");

  useEffect(() => {
    const onPopState = () => setPath(window.location.pathname || "/");
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = useCallback((to: string) => {
    if (window.location.pathname !== to) {
      window.history.pushState({}, "", to);
      setPath(to);
    }
  }, []);

  return { path, navigate };
}

export function NavLink({
  to,
  currentPath,
  onNavigate,
  children,
  className = "",
  sections = [],
  ariaLabel,
  exact = false,
}: {
  to: string;
  currentPath: string;
  onNavigate: (to: string) => void;
  children: ReactNode;
  className?: string;
  /** Other path prefixes whose detail pages belong to this link's section ("/stops" for "/lines"). */
  sections?: string[];
  /** A name other than the link text, for an icon link whose text is a badge (the notification bell). */
  ariaLabel?: string;
  /** Active on its own page only, as a tab is: "/tickets" must not stay active on "/tickets/mine". */
  exact?: boolean;
}) {
  // On its own page the link is the current page; on a detail page of its section it stays
  // highlighted but is only the current location, so screen readers do not announce it as the page.
  const isPage = currentPath === to;
  const inSection =
    !exact &&
    (sections.includes(currentPath) ||
      [to, ...sections].some((prefix) => prefix !== "/" && currentPath.startsWith(`${prefix}/`)));
  const isActive = isPage || inSection;

  const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    onNavigate(to);
  };

  return (
    <a
      href={to}
      onClick={handleClick}
      aria-current={isPage ? "page" : inSection ? "true" : undefined}
      aria-label={ariaLabel}
      className={`${className} ${isActive ? "nav-link--active" : ""}`.trim()}
    >
      {children}
    </a>
  );
}
