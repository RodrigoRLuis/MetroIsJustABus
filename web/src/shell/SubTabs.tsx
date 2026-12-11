import { NavLink } from "../router";

/**
 * Two or more tabs of one screen, each a link with its own address (redesign-web-shell TD-010). They span the
 * content column in equal parts, and only the open one is marked, as the current page: one tab's address may begin
 * with another's ("/tickets/mine" and "/tickets"), so they match exactly.
 */
export function SubTabs({
  label,
  tabs,
  path,
  navigate,
}: {
  label: string;
  tabs: ReadonlyArray<{ to: string; label: string }>;
  path: string;
  navigate: (to: string) => void;
}) {
  return (
    <nav className="sub-tabs" aria-label={label}>
      {tabs.map((tab) => (
        <NavLink key={tab.to} to={tab.to} currentPath={path} onNavigate={navigate} className="sub-tab" exact>
          {tab.label}
        </NavLink>
      ))}
    </nav>
  );
}
