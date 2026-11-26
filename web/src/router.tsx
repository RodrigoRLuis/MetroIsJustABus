import { useCallback, useEffect, useState, type MouseEvent, type ReactNode } from "react";

export const PASSENGER_ROUTES = [
  "/",
  "/lines",
  "/tickets",
  "/subscriptions",
  "/account",
] as const;

export const STAFF_ROUTES = ["/staff"] as const;

export type KnownRoute =
  | (typeof PASSENGER_ROUTES)[number]
  | (typeof STAFF_ROUTES)[number];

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
}: {
  to: string;
  currentPath: string;
  onNavigate: (to: string) => void;
  children: ReactNode;
  className?: string;
}) {
  const isActive = currentPath === to;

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
      aria-current={isActive ? "page" : undefined}
      className={`${className} ${isActive ? "nav-link--active" : ""}`.trim()}
    >
      {children}
    </a>
  );
}
