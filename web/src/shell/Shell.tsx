import { useEffect, useId, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { useAuth } from "../auth/AuthContext";
import { fill, useI18n } from "../i18n";
import { useUnreadNotifications } from "../notifications/UnreadContext";
import { NavLink } from "../router";
import { THEME_CHOICES, useTheme, type ThemeChoice } from "../theme/ThemeContext";
import type { TranslationKey } from "../i18n/en";

const THEME_KEY: Record<ThemeChoice, TranslationKey> = {
  light: "theme.light",
  dark: "theme.dark",
  system: "theme.system",
};

/** Initials of the first two words of the display name, else the email's first letter (redesign-web-shell TD-002). */
export function initials(displayName?: string | null, email?: string | null): string {
  const words = (displayName ?? "").trim().split(/\s+/).filter(Boolean);
  // Array.from takes whole characters, so a name starting with an accent or an emoji is not split.
  const letters = words.slice(0, 2).map((word) => Array.from(word)[0]);
  if (letters.length > 0) {
    return letters.join("").toLocaleUpperCase();
  }
  const first = Array.from((email ?? "").trim())[0];
  return first ? first.toLocaleUpperCase() : "";
}

/** The badge text: the count, or "9+" above nine (TD-003). */
export function badgeText(unread: number): string {
  return unread > 9 ? "9+" : String(unread);
}

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {children}
    </svg>
  );
}

const ICONS = {
  lines: <Icon><circle cx="6" cy="18" r="2" /><circle cx="18" cy="6" r="2" /><path d="M8 18h5a3 3 0 0 0 3-3V9a1 1 0 0 1 1-1" /></Icon>,
  disruptions: <Icon><path d="M12 3 2 20h20L12 3Z" /><path d="M12 10v4M12 17h.01" /></Icon>,
  tickets: <Icon><path d="M3 8a2 2 0 0 0 0 4v4h18v-4a2 2 0 0 0 0-4V4H3v4Z" transform="translate(0 2)" /><path d="M14 6v12" strokeDasharray="2 2" /></Icon>,
  bell: <Icon><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" /></Icon>,
  person: <Icon><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></Icon>,
};

/** Lines & Stops, Disruptions and Tickets: a bottom bar on phones, centred in the top bar on wide screens (TD-001). */
function PrimaryNav({ path, navigate }: { path: string; navigate: (to: string) => void }) {
  const { t } = useI18n();
  return (
    <nav className="app-nav" aria-label={t("nav.mainLabel")}>
      <NavLink to="/lines" sections={["/stops", "/trips"]} currentPath={path} onNavigate={navigate} className="nav-link">
        {ICONS.lines}
        <span>{t("nav.lines")}</span>
      </NavLink>
      <NavLink to="/disruptions" currentPath={path} onNavigate={navigate} className="nav-link">
        {ICONS.disruptions}
        <span>{t("nav.disruptions")}</span>
      </NavLink>
      <NavLink to="/tickets" currentPath={path} onNavigate={navigate} className="nav-link">
        {ICONS.tickets}
        <span>{t("nav.tickets")}</span>
      </NavLink>
    </nav>
  );
}

/** The passenger's bell, a link to the notifications screen with the unread badge (TD-003). */
function NotificationBell({ path, navigate }: { path: string; navigate: (to: string) => void }) {
  const { t } = useI18n();
  const { unread } = useUnreadNotifications();
  const shown = unread !== null && unread > 0;
  const label = shown
    ? `${t("nav.notifications")}, ${fill(t(unread === 1 ? "notify.unread.one" : "notify.unread.other"), { count: unread })}`
    : t("nav.notifications");
  return (
    <NavLink to="/notifications" currentPath={path} onNavigate={navigate} className="icon-button" ariaLabel={label}>
      {ICONS.bell}
      {shown && (
        <span className="badge" aria-hidden="true" data-testid="unread-badge">
          {badgeText(unread)}
        </span>
      )}
    </NavLink>
  );
}

/** The theme choice as three toggle buttons, shared by the account menu and the footer (TD-005, TD-008). */
function ThemeButtons() {
  const { t } = useI18n();
  const { choice, setChoice } = useTheme();
  const labelId = useId();
  return (
    <div>
      <span className="segmented-label" id={labelId}>
        {t("theme.label")}
      </span>
      <div className="segmented" role="group" aria-labelledby={labelId}>
        {THEME_CHOICES.map((option) => (
          <button key={option} type="button" aria-pressed={choice === option} onClick={() => setChoice(option)}>
            {t(THEME_KEY[option])}
          </button>
        ))}
      </div>
    </div>
  );
}

/**
 * The avatar and its menu, a disclosure rather than an ARIA menu: links stay links and Tab moves through them
 * (TD-002). Escape closes it and returns the focus to the avatar; a choice or a press outside closes it.
 */
function AccountMenu({ path, navigate }: { path: string; navigate: (to: string) => void }) {
  const { t } = useI18n();
  const { claims, account, signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) {
      return;
    }
    const onPointerDown = (event: Event) => {
      if (!wrapper.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        // Focus returns to the avatar only from inside the menu; Escape elsewhere must not move it.
        if (wrapper.current?.contains(document.activeElement)) {
          button.current?.focus();
        }
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const go = (to: string) => {
    setOpen(false);
    navigate(to);
  };
  const letters = initials(account?.display_name, account?.email);
  const name = account?.display_name?.trim() || account?.email || "";

  return (
    <div className="account-menu" ref={wrapper}>
      <button
        ref={button}
        type="button"
        className="avatar"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
      >
        {/* The initials are a picture of the account, like an avatar image, so they are hidden from assistive
            technology and the button is named by text instead (WCAG 2.5.3 applies to text labels). */}
        <span aria-hidden="true">{letters || ICONS.person}</span>
        <span className="visually-hidden">
          {name ? fill(t("nav.accountMenu"), { name }) : t("nav.accountMenuAnonymous")}
        </span>
      </button>
      <div className="account-menu__panel" id={panelId} hidden={!open}>
        {account && (
          <p className="account-menu__who">
            <strong>{account.display_name}</strong>
            <span>{account.email}</span>
          </p>
        )}
        <ul className="account-menu__list">
          <li>
            <MenuLink to="/account" path={path} onNavigate={go}>
              {t("nav.settings")}
            </MenuLink>
          </li>
          {claims?.role === "passenger" && (
            <li>
              <MenuLink to="/subscriptions" path={path} onNavigate={go}>
                {t("nav.subscriptions")}
              </MenuLink>
            </li>
          )}
          {claims?.role === "staff" && (
            <li>
              <MenuLink to="/staff" path={path} onNavigate={go} sections={["/staff"]}>
                {t("nav.staffOperations")}
              </MenuLink>
            </li>
          )}
        </ul>
        <div className="account-menu__section account-menu__section--padded">
          <ThemeButtons />
        </div>
        <div className="account-menu__section">
          <button
            type="button"
            className="account-menu__item"
            onClick={() => {
              setOpen(false);
              signOut();
            }}
          >
            {t("auth.signOut")}
          </button>
        </div>
      </div>
    </div>
  );
}

function MenuLink({
  to,
  path,
  onNavigate,
  sections,
  children,
}: {
  to: string;
  path: string;
  onNavigate: (to: string) => void;
  sections?: string[];
  children: ReactNode;
}) {
  return (
    <NavLink to={to} currentPath={path} onNavigate={onNavigate} sections={sections} className="account-menu__item">
      {children}
    </NavLink>
  );
}

/** The top bar: the app name links home, the primary navigation, and the account area (TD-001, TD-002, TD-003). */
export function TopBar({ path, navigate }: { path: string; navigate: (to: string) => void }) {
  const { t } = useI18n();
  const { claims } = useAuth();
  const goHome = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    navigate("/");
  };
  return (
    <header className="top-bar">
      <div className="top-bar__inner">
        <p className="app-brand">
          <a href="/" onClick={goHome} aria-current={path === "/" ? "page" : undefined}>
            <span className="app-brand__mark" aria-hidden="true">
              {ICONS.lines}
            </span>
            {t("app.name")}
          </a>
        </p>
        <PrimaryNav path={path} navigate={navigate} />
        <div className="account-area">
          {claims ? (
            <>
              {claims.role === "passenger" && <NotificationBell path={path} navigate={navigate} />}
              <AccountMenu path={path} navigate={navigate} />
            </>
          ) : (
            <NavLink to="/account" currentPath={path} onNavigate={navigate} className="btn-sign-in">
              {t("nav.signIn")}
            </NavLink>
          )}
        </div>
      </div>
    </header>
  );
}

/** Language, theme and the System status link, for every user (TD-008). */
export function Footer({ path, navigate }: { path: string; navigate: (to: string) => void }) {
  const { locale, setLocale, t } = useI18n();
  return (
    <footer className="app-footer">
      <div className="app-footer__inner">
        <div>
          <span className="segmented-label" id="footer-language">
            {t("lang.label")}
          </span>
          <div className="segmented" role="group" aria-labelledby="footer-language">
            <button type="button" aria-pressed={locale === "en"} onClick={() => setLocale("en")}>
              {t("lang.en")}
            </button>
            <button type="button" aria-pressed={locale === "pt"} onClick={() => setLocale("pt")}>
              {t("lang.pt")}
            </button>
          </div>
        </div>
        <ThemeButtons />
        <p className="app-footer__status">
          <NavLink to="/status" currentPath={path} onNavigate={navigate}>
            {t("status.title")}
          </NavLink>
        </p>
      </div>
    </footer>
  );
}
